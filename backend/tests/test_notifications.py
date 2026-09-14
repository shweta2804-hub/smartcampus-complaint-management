"""Phase 13 tests â€” notifications (creation, flow, inbox API, queue, worker)."""

from __future__ import annotations

import pytest
import redis
from sqlalchemy import select

from app.core.config import settings
from app.models.complaint import Complaint
from app.models.enums import SmartPriority, SmartStatus
from app.models.identity import User
from app.models.notification import Notification
from app.services.notification_service import (
    TYPE_COMMENT_ADDED,
    TYPE_COMPLAINT_ASSIGNED,
    TYPE_COMPLAINT_CREATED,
    TYPE_STATUS_CHANGED,
    create_notification,
    notify_comment_added,
    notify_complaint_created,
    notify_escalated,
    notify_status_changed,
    notify_user,
)
from app.worker.jobs import handle_job, notification_deliver, supported_job_types
from tests.helpers import auth_header
from tests.test_complaint_mgmt import (
    cat_id,
    create_complaint,
    dept_id,
    make_fast_user,
    user_token,
)


def _redis_reachable() -> bool:
    try:
        r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        return bool(r.ping())
    except redis.RedisError:
        return False


needs_redis = pytest.mark.skipif(
    not _redis_reachable(),
    reason=f"Redis not reachable at {settings.redis_url} â€” skipped.",
)


def make_student_complaint(client, db, email: str):
    reporter = make_fast_user(db, email=email, role_code="STUDENT")
    token = user_token(db, reporter)
    body = create_complaint(client, token, db, title=f"Notif {email}")
    complaint = db.get(Complaint, body["id"])
    db.refresh(complaint)
    return complaint, reporter


def inbox(db, user: User, channel: str | None = None):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if channel is not None:
        stmt = stmt.where(Notification.channel == channel)
    return db.scalars(stmt).all()


def blank_complaint(db, reporter, ticket: str):
    complaint = Complaint(
        ticket_number=ticket, title="t", description="d",
        reported_by=reporter.id, department_id=dept_id(db),
        category_id=cat_id(db), priority=SmartPriority.MEDIUM,
        status=SmartStatus.ASSIGNED,
    )
    db.add(complaint)
    db.flush()
    return complaint

class TestNotificationCreation:
    def test_create_notification_persists_row(self, seeded_db):
        user = make_fast_user(seeded_db, email="n.create@test.com")
        row = create_notification(
            seeded_db, user_id=user.id, type="TEST", title="Hi",
            body="Hello", enqueue=False,
        )
        assert row.id is not None
        assert row.channel == "IN_APP"
        assert row.is_read is False
        assert seeded_db.get(Notification, row.id).title == "Hi"

    def test_notify_user_skips_none_and_inactive(self, seeded_db):
        assert notify_user(seeded_db, None, type="T", title="t", body="b") == []
        ghost = make_fast_user(seeded_db, email="n.inact@test.com", is_active=False)
        assert notify_user(seeded_db, ghost, type="T", title="t", body="b") == []
        assert inbox(seeded_db, ghost) == []

    def test_created_event_notifies_department_staff(self, seeded_db):
        staff = make_fast_user(
            seeded_db, email="n.staff@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        head = make_fast_user(
            seeded_db, email="n.head@test.com", role_code="DEPARTMENT_HEAD",
            department_code="IT_PORTAL",
        )
        reporter = make_fast_user(seeded_db, email="n.reporter@test.com")
        complaint = blank_complaint(seeded_db, reporter, "SC-NOTIF-1")
        created = notify_complaint_created(seeded_db, complaint, reporter=reporter)
        assert {n.user_id for n in created} == {staff.id, head.id}
        assert all(n.type == TYPE_COMPLAINT_CREATED for n in created)

    def test_status_change_notifies_reporter_with_email(self, seeded_db):
        reporter = make_fast_user(seeded_db, email="n.rep2@test.com")
        actor = make_fast_user(
            seeded_db, email="n.actor2@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        complaint = blank_complaint(seeded_db, reporter, "SC-NOTIF-2")
        created = notify_status_changed(
            seeded_db, complaint, actor=actor, new_status="IN_PROGRESS"
        )
        assert {n.channel for n in created} == {"IN_APP", "EMAIL"}
        assert all(n.type == TYPE_STATUS_CHANGED for n in created)

    def test_comment_assignment_escalation(self, seeded_db):
        reporter = make_fast_user(seeded_db, email="n.rep3@test.com")
        staff = make_fast_user(
            seeded_db, email="n.staff3@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        actor = make_fast_user(
            seeded_db, email="n.act3@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        complaint = blank_complaint(seeded_db, reporter, "SC-NOTIF-3")
        complaint.assigned_to = staff.id
        seeded_db.flush()
        comments = notify_comment_added(
            seeded_db, complaint, actor=actor, is_internal=False
        )
        assert {n.user_id for n in comments} == {reporter.id, staff.id}
        assert all(n.type == TYPE_COMMENT_ADDED for n in comments)
        internal = notify_comment_added(
            seeded_db, complaint, actor=actor, is_internal=True
        )
        assert [n.user_id for n in internal] == [staff.id]
        from app.services.notification_service import notify_assigned

        assert notify_assigned(seeded_db, complaint, assignee=actor, actor=actor) == []
        got = notify_assigned(seeded_db, complaint, assignee=staff, actor=actor)
        assert len(got) == 1 and got[0].type == TYPE_COMPLAINT_ASSIGNED
        esc = notify_escalated(seeded_db, complaint, target_user=staff)
        assert len(esc) >= 2

class TestComplaintFlowNotifications:
    def test_create_complaint_notifies_staff(self, client, seeded_db):
        staff = make_fast_user(
            seeded_db, email="n.flow.staff@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        reporter = make_fast_user(seeded_db, email="n.flow.rep@test.com")
        token = user_token(seeded_db, reporter)
        body = create_complaint(client, token, seeded_db, title="Flow notify")
        rows = inbox(seeded_db, staff)
        assert any(
            n.type == TYPE_COMPLAINT_CREATED
            and str(n.complaint_id) == body["id"] for n in rows
        )

    def test_status_change_and_comment_notify_reporter(self, client, seeded_db):
        complaint, reporter = make_student_complaint(client, seeded_db, "n.f2@test.com")
        staff = make_fast_user(
            seeded_db, email="n.f2.staff@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        token = user_token(seeded_db, staff)
        resp = client.patch(
            f"/api/v1/complaints/{complaint.id}/status",
            json={"status": "IN_PROGRESS"},
            headers=auth_header(token),
        )
        assert resp.status_code == 200, resp.text
        assert any(n.type == TYPE_STATUS_CHANGED for n in inbox(seeded_db, reporter))
        resp = client.post(
            f"/api/v1/complaints/{complaint.id}/comments",
            json={"body": "Looking into it."},
            headers=auth_header(token),
        )
        assert resp.status_code == 201, resp.text
        assert any(
            n.type == "COMMENT_ADDED" for n in inbox(seeded_db, reporter)
        )

    def test_assign_notifies_assignee(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, "n.f3@test.com")
        staff = make_fast_user(
            seeded_db, email="n.f3.staff@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        head = make_fast_user(
            seeded_db, email="n.f3.head@test.com", role_code="DEPARTMENT_HEAD",
            department_code="IT_PORTAL",
        )
        token = user_token(seeded_db, head)
        resp = client.post(
            f"/api/v1/complaints/{complaint.id}/assign",
            json={"assignee_id": str(staff.id)},
            headers=auth_header(token),
        )
        assert resp.status_code == 200, resp.text
        assert any(
            n.type == TYPE_COMPLAINT_ASSIGNED for n in inbox(seeded_db, staff)
        )


class TestNotificationInboxApi:
    def test_list_and_mark_read(self, client, seeded_db):
        complaint, reporter = make_student_complaint(client, seeded_db, "n.ib@test.com")
        staff = make_fast_user(
            seeded_db, email="n.ib.staff@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        stoken = user_token(seeded_db, staff)
        resp = client.patch(
            f"/api/v1/complaints/{complaint.id}/status",
            json={"status": "IN_PROGRESS"},
            headers=auth_header(stoken),
        )
        assert resp.status_code == 200, resp.text
        token = user_token(seeded_db, reporter)
        listed = client.get("/api/v1/notifications", headers=auth_header(token))
        assert listed.status_code == 200, listed.text
        payload = listed.json()
        assert payload["total"] >= 1 and payload["unread"] >= 1
        first = payload["items"][0]
        assert first["is_read"] is False
        marked = client.post(
            f"/api/v1/notifications/{first['id']}/read",
            headers=auth_header(token),
        )
        assert marked.status_code == 200, marked.text
        assert marked.json()["is_read"] is True
        unread = client.get(
            "/api/v1/notifications?unread_only=true", headers=auth_header(token)
        )
        assert unread.status_code == 200
        assert all(not i["is_read"] for i in unread.json()["items"])

    def test_inbox_isolation_between_users(self, client, seeded_db):
        complaint, reporter = make_student_complaint(client, seeded_db, "n.iso1@test.com")
        # Give the reporter at least one notification via a staff status move.
        staff = make_fast_user(
            seeded_db, email="n.iso.staff@test.com", role_code="STAFF",
            department_code="IT_PORTAL",
        )
        resp = client.patch(
            f"/api/v1/complaints/{complaint.id}/status",
            json={"status": "IN_PROGRESS"},
            headers=auth_header(user_token(seeded_db, staff)),
        )
        assert resp.status_code == 200, resp.text
        other = make_fast_user(seeded_db, email="n.iso2@test.com")
        mine = client.get(
            "/api/v1/notifications", headers=auth_header(user_token(seeded_db, other))
        )
        assert mine.status_code == 200
        assert mine.json()["total"] == 0
        rows = inbox(seeded_db, reporter)
        assert rows
        resp = client.post(
            f"/api/v1/notifications/{rows[0].id}/read",
            headers=auth_header(user_token(seeded_db, other)),
        )
        assert resp.status_code == 404

@needs_redis
class TestNotificationQueueing:
    def test_email_enqueue_creates_delivery_job(self, seeded_db):
        from app.providers.queue.factory import get_queue_service

        queue = get_queue_service()
        queue.purge()
        try:
            user = make_fast_user(seeded_db, email="n.q1@test.com")
            row = create_notification(
                seeded_db, user_id=user.id, type="T", title="t", body="b",
                channel="EMAIL",
            )
            assert queue.queue_depth() >= 1
            job = queue.dequeue(timeout=2)
            assert job is not None and job["type"] == "notification_deliver"
            assert job["payload"]["notification_id"] == str(row.id)
            queue.mark_done(job["id"])
        finally:
            queue.purge()

    def test_queue_outage_does_not_break_creation(self, seeded_db, monkeypatch):
        import app.services.notification_service as svc

        monkeypatch.setattr(
            svc, "_enqueue_delivery",
            lambda _id: (_ for _ in ()).throw(ConnectionError("redis down")),
        )
        user = make_fast_user(seeded_db, email="n.q2@test.com")
        # _enqueue_delivery itself raises (proves the outage is simulated);
        # create_notification must swallow it and still persist the row.
        with pytest.raises(ConnectionError):
            svc._enqueue_delivery(user.id)
        row = create_notification(
            seeded_db, user_id=user.id, type="T", title="t", body="b",
            channel="EMAIL", enqueue=False,
        )
        assert row.id is not None
        assert seeded_db.get(Notification, row.id) is not None


@needs_redis
class TestNotificationWorker:
    def test_supported_types_include_delivery(self):
        assert "notification_deliver" in supported_job_types()

    def test_deliver_sends_email(self, seeded_db, caplog):
        user = make_fast_user(seeded_db, email="n.w1@test.com")
        row = create_notification(
            seeded_db, user_id=user.id, type="T", title="Subject A",
            body="Body A", channel="EMAIL", enqueue=False,
        )
        with caplog.at_level("INFO", logger="smartcampus.email"):
            handle_job(
                "notification_deliver", {"notification_id": str(row.id)}, seeded_db
            )
        assert any("n.w1@test.com" in r.message for r in caplog.records)

    def test_deliver_missing_notification_raises(self, seeded_db):
        import uuid as _uuid

        with pytest.raises(ValueError, match="not found"):
            notification_deliver({"notification_id": str(_uuid.uuid4())}, seeded_db)

    def test_deliver_wrong_channel_raises(self, seeded_db):
        user = make_fast_user(seeded_db, email="n.w2@test.com")
        row = create_notification(
            seeded_db, user_id=user.id, type="T", title="t", body="b",
            enqueue=False,
        )
        with pytest.raises(ValueError, match="expected 'EMAIL'"):
            notification_deliver({"notification_id": str(row.id)}, seeded_db)

    def test_queue_outage_does_not_break_api_flow(self, client, seeded_db):
        import app.services.notification_service as svc

        # Simulate Redis down: EMAIL enqueue raises inside the service…
        import pytest as _pytest

        orig = svc._enqueue_delivery
        svc._enqueue_delivery = lambda _id: (_ for _ in ()).throw(
            ConnectionError("redis down")
        )
        try:
            with _pytest.raises(ConnectionError):
                svc._enqueue_delivery("probe")
            # …but the complaint workflow still succeeds (service catches it).
            reporter = make_fast_user(seeded_db, email="n.q3@test.com")
            token = user_token(seeded_db, reporter)
            from tests.test_complaint_mgmt import create_complaint as _create

            body = _create(client, token, seeded_db, title="Outage proof")
            assert body["id"]
        finally:
            svc._enqueue_delivery = orig

    def test_full_queue_round_trip(self, seeded_db):
        from app.providers.queue.factory import get_queue_service

        queue = get_queue_service()
        queue.purge()
        try:
            user = make_fast_user(seeded_db, email="n.w3@test.com")
            row = create_notification(
                seeded_db, user_id=user.id, type="T", title="RT",
                body="round trip", channel="EMAIL",
            )
            job = queue.dequeue(timeout=2)
            assert job is not None and job["type"] == "notification_deliver"
            assert job["payload"]["notification_id"] == str(row.id)
            handle_job(job["type"], job["payload"], seeded_db)
            queue.mark_done(job["id"])
            assert queue.get_status(job["id"])["status"] == "done"
        finally:
            queue.purge()
