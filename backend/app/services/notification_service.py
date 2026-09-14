"""Notification service (Phase 13).

Creates ``Notification`` rows (the Phase 2 ``notifications`` table) and, for the
EMAIL channel, enqueues a ``notification_deliver`` job on the Phase 12 queue so
delivery happens in the worker — never blocking the complaint workflow.

Flow
----
- IN_APP: a DB row is the delivery. Created synchronously in the request
  transaction (cheap INSERT, no I/O) — visible immediately in the inbox.
- EMAIL: a DB row (``channel='EMAIL'``) is created for the audit trail, then a
  ``notification_deliver`` job carrying the notification id is enqueued. The
  worker resolves the recipient + renders the message and sends it through the
  configured email provider (``console`` in dev). Failures raise so the queue
  retries up to ``max_attempts``; the DB row is the system of record either way.

The enqueue step itself never breaks the caller: if Redis is down the API
request still succeeds (the IN_APP/EMAIL rows are committed) and the delivery
job is simply skipped with a logged warning.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.identity import User
from app.models.notification import Notification

logger = logging.getLogger("smartcampus.notifications")

# Notification types stored in ``notifications.type``.
TYPE_COMPLAINT_CREATED = "COMPLAINT_CREATED"
TYPE_STATUS_CHANGED = "STATUS_CHANGED"
TYPE_COMPLAINT_RESOLVED = "COMPLAINT_RESOLVED"
TYPE_COMPLAINT_ASSIGNED = "COMPLAINT_ASSIGNED"
TYPE_COMPLAINT_ESCALATED = "COMPLAINT_ESCALATED"
TYPE_COMMENT_ADDED = "COMMENT_ADDED"

CHANNEL_IN_APP = "IN_APP"
CHANNEL_EMAIL = "EMAIL"


def _enqueue_delivery(notification_id: uuid.UUID) -> str | None:
    """Enqueue a ``notification_deliver`` job. Returns job id or None.

    Never raises: queue outages must not break the complaint workflow.
    The import is local so the service layer never hard-depends on the queue.
    """
    try:
        from app.providers.queue.factory import get_queue_service

        queue = get_queue_service()
        return queue.enqueue(
            "notification_deliver",
            {"notification_id": str(notification_id)},
        )
    except Exception as exc:  # Redis down, misconfigured provider, ...
        logger.warning(
            "notification %s: delivery job skipped (queue unavailable): %s",
            notification_id,
            exc,
        )
        return None


def create_notification(
    db: Session,
    *,
    user_id: uuid.UUID,
    type: str,
    title: str,
    body: str,
    complaint_id: uuid.UUID | None = None,
    channel: str = CHANNEL_IN_APP,
    enqueue: bool = True,
) -> Notification:
    """Persist one notification row; enqueue delivery for EMAIL channel.

    ``enqueue=False`` is for tests that want the row without touching Redis.
    """
    notification = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        complaint_id=complaint_id,
        channel=channel,
    )
    db.add(notification)
    db.flush()  # materialise id before the job payload references it
    if enqueue and channel == CHANNEL_EMAIL:
        _enqueue_delivery(notification.id)
    return notification


def notify_user(
    db: Session,
    user: User | None,
    *,
    type: str,
    title: str,
    body: str,
    complaint: Complaint | None = None,
    email: bool = False,
) -> list[Notification]:
    """Notify one user (None-safe): IN_APP row always, EMAIL row when asked.

    Returns the created rows (empty when ``user`` is None or inactive).
    """
    if user is None or not user.is_active:
        return []
    created = [
        create_notification(
            db,
            user_id=user.id,
            type=type,
            title=title,
            body=body,
            complaint_id=complaint.id if complaint is not None else None,
        )
    ]
    if email and user.email:
        created.append(
            create_notification(
                db,
                user_id=user.id,
                type=type,
                title=title,
                body=body,
                complaint_id=complaint.id if complaint is not None else None,
                channel=CHANNEL_EMAIL,
            )
        )
    return created


def notify_users(
    db: Session,
    users: list[User],
    *,
    type: str,
    title: str,
    body: str,
    complaint: Complaint | None = None,
    email: bool = False,
    skip_user_id: uuid.UUID | None = None,
) -> list[Notification]:
    """Notify many users, optionally skipping one (e.g. the actor)."""
    created: list[Notification] = []
    for user in users:
        if skip_user_id is not None and user.id == skip_user_id:
            continue
        created.extend(
            notify_user(
                db, user, type=type, title=title, body=body,
                complaint=complaint, email=email,
            )
        )
    return created


# --- event helpers (called from complaint/assignment/SLA flows) ----------------


def department_staff(db: Session, department_id: uuid.UUID) -> list[User]:
    """Active STAFF + DEPARTMENT_HEAD users of one department."""
    from app.core import permissions
    from app.models.identity import Role

    staff_role = db.scalar(select(Role).where(Role.code == permissions.STAFF))
    head_role = db.scalar(
        select(Role).where(Role.code == permissions.DEPARTMENT_HEAD)
    )
    role_ids = [r.id for r in (staff_role, head_role) if r is not None]
    if not role_ids:
        return []
    return list(
        db.scalars(
            select(User).where(
                User.role_id.in_(role_ids),
                User.is_active.is_(True),
                User.department_id == department_id,
            )
        ).all()
    )


def notify_complaint_created(
    db: Session, complaint: Complaint, *, reporter: User,
) -> list[Notification]:
    """New complaint: notify the department's staff + head (skip reporter)."""
    return notify_users(
        db,
        department_staff(db, complaint.department_id),
        type=TYPE_COMPLAINT_CREATED,
        title=f"New complaint {complaint.ticket_number}",
        body=f"{complaint.title} reported in your department.",
        complaint=complaint,
        skip_user_id=reporter.id,
    )


def notify_status_changed(
    db: Session, complaint: Complaint, *, actor: User, new_status: str,
) -> list[Notification]:
    """Status change: notify the reporter (skip the actor when identical)."""
    reporter = db.get(User, complaint.reported_by)
    title = f"Complaint {complaint.ticket_number} is now {new_status}"
    body = f"Status changed to {new_status} by {actor.full_name}."
    created = notify_user(
        db,
        reporter if reporter is not None and reporter.id != actor.id else None,
        type=TYPE_STATUS_CHANGED if new_status != "RESOLVED" else TYPE_COMPLAINT_RESOLVED,
        title=title,
        body=body,
        complaint=complaint,
        email=True,
    )
    assignee = db.get(User, complaint.assigned_to) if complaint.assigned_to else None
    if assignee is not None and assignee.id != actor.id and (
        reporter is None or assignee.id != reporter.id
    ):
        created.extend(
            notify_user(
                db, assignee, type=TYPE_STATUS_CHANGED, title=title,
                body=body, complaint=complaint,
            )
        )
    return created


def notify_comment_added(
    db: Session, complaint: Complaint, *, actor: User, is_internal: bool,
) -> list[Notification]:
    """New comment: reporter <-> assignee cross-notify (internal = staff only)."""
    title = f"New comment on {complaint.ticket_number}"
    body = f"{actor.full_name} commented on '{complaint.title}'."
    targets: list[User | None] = []
    reporter = db.get(User, complaint.reported_by)
    assignee = db.get(User, complaint.assigned_to) if complaint.assigned_to else None
    if is_internal:
        if assignee is not None and assignee.id != actor.id:
            targets.append(assignee)
    else:
        if reporter is not None and reporter.id != actor.id:
            targets.append(reporter)
        if (
            assignee is not None
            and assignee.id != actor.id
            and (reporter is None or assignee.id != reporter.id)
        ):
            targets.append(assignee)
    created: list[Notification] = []
    for target in targets:
        created.extend(
            notify_user(
                db, target, type=TYPE_COMMENT_ADDED, title=title,
                body=body, complaint=complaint,
            )
        )
    return created


def notify_assigned(
    db: Session, complaint: Complaint, *, assignee: User, actor: User,
) -> list[Notification]:
    """Assignment: notify the assignee (skip self-assignment noise)."""
    if assignee.id == actor.id:
        return []
    return notify_user(
        db,
        assignee,
        type=TYPE_COMPLAINT_ASSIGNED,
        title=f"You were assigned {complaint.ticket_number}",
        body=f"'{complaint.title}' was assigned to you by {actor.full_name}.",
        complaint=complaint,
    )


def notify_escalated(
    db: Session, complaint: Complaint, *, target_user: User | None,
) -> list[Notification]:
    """Escalation: notify reporter + escalation target (IN_APP only)."""
    title = f"Complaint {complaint.ticket_number} escalated"
    created = notify_user(
        db,
        db.get(User, complaint.reported_by),
        type=TYPE_COMPLAINT_ESCALATED,
        title=title,
        body=f"'{complaint.title}' was escalated per its SLA rule.",
        complaint=complaint,
        email=True,
    )
    if target_user is not None:
        created.extend(
            notify_user(
                db,
                target_user,
                type=TYPE_COMPLAINT_ESCALATED,
                title=title,
                body=f"'{complaint.title}' was escalated to your role.",
                complaint=complaint,
            )
        )
    return created
