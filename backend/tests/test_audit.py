"""Phase 15 tests — audit-log visibility (Audit UI backend).

The audit list endpoint must mirror the complaint RBAC: ADMIN sees every row,
STAFF/DEPARTMENT_HEAD see their department's complaint rows (plus own
actions), STUDENT/FACULTY see only complaints they reported (plus own
actions). Every complaint mutation in these tests goes through the real API,
so the rows under assertion are exactly what the Audit UI will render.
"""

from __future__ import annotations

from tests.helpers import auth_header
from tests.test_complaint_mgmt import create_complaint, make_fast_user, user_token

AUDIT = "/api/v1/audit"


def test_audit_requires_authentication(client, seeded_db):
    assert client.get(AUDIT).status_code == 401


def test_create_complaint_writes_create_audit_row(client, seeded_db):
    user = make_fast_user(seeded_db, email="audit.create@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    rows = client.get(AUDIT, headers=auth_header(token)).json()["items"]
    mine = [r for r in rows if r["entity_id"] == body["id"]]
    assert mine, "the reporter must see an audit row for their own complaint"
    assert all(r["entity_type"] == "complaint" for r in mine)


def test_student_cannot_see_other_students_complaint_history(client, seeded_db):
    alice = make_fast_user(seeded_db, email="audit.alice@campus.edu")
    bob = make_fast_user(seeded_db, email="audit.bob@campus.edu")
    alice_body = create_complaint(client, user_token(seeded_db, alice), seeded_db)
    bob_body = create_complaint(client, user_token(seeded_db, bob), seeded_db)

    rows = client.get(AUDIT, headers=auth_header(user_token(seeded_db, alice))).json()
    ids = {r["entity_id"] for r in rows["items"] if r["entity_type"] == "complaint"}
    assert str(alice_body["id"]) in ids
    assert str(bob_body["id"]) not in ids
    assert rows["total"] >= 1


def test_admin_sees_audit_rows_across_reporters(client, seeded_db):
    admin = make_fast_user(seeded_db, email="audit.admin@campus.edu", role_code="ADMIN")
    u1 = make_fast_user(seeded_db, email="audit.u1@campus.edu")
    u2 = make_fast_user(seeded_db, email="audit.u2@campus.edu")
    b1 = create_complaint(client, user_token(seeded_db, u1), seeded_db)
    b2 = create_complaint(client, user_token(seeded_db, u2), seeded_db)

    rows = client.get(AUDIT, headers=auth_header(user_token(seeded_db, admin))).json()
    ids = {r["entity_id"] for r in rows["items"] if r["entity_type"] == "complaint"}
    assert {str(b1["id"]), str(b2["id"])} <= ids


def test_staff_sees_department_complaint_history(client, seeded_db):
    """STAFF of IT_PORTAL sees IT_PORTAL complaints from any reporter."""
    staff = make_fast_user(
        seeded_db, email="audit.staff@campus.edu", role_code="STAFF",
        department_code="IT_PORTAL",
    )
    other = make_fast_user(seeded_db, email="audit.other@campus.edu")
    body = create_complaint(client, user_token(seeded_db, other), seeded_db)

    rows = client.get(AUDIT, headers=auth_header(user_token(seeded_db, staff))).json()
    ids = {r["entity_id"] for r in rows["items"] if r["entity_type"] == "complaint"}
    assert str(body["id"]) in ids


def test_audit_action_filter_narrows_results(client, seeded_db):
    user = make_fast_user(seeded_db, email="audit.filter@campus.edu")
    token = user_token(seeded_db, user)
    create_complaint(client, token, seeded_db)

    response = client.get(
        AUDIT, params={"action": "COMPLAINT.CREATE"}, headers=auth_header(token)
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert items, "expected at least one COMPLAINT.CREATE row"
    assert all(r["action"] == "COMPLAINT.CREATE" for r in items)


def test_audit_entity_filter_and_pagination_shape(client, seeded_db):
    user = make_fast_user(seeded_db, email="audit.page@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    page = client.get(
        AUDIT,
        params={"entity_id": body["id"], "limit": 1, "offset": 0},
        headers=auth_header(token),
    ).json()
    assert page["limit"] == 1 and page["offset"] == 0
    assert page["total"] >= 1 and len(page["items"]) == 1
    assert page["items"][0]["entity_id"] == body["id"]
    assert page["items"][0]["actor_name"] is not None


def test_status_change_appends_audit_history(client, seeded_db):
    """A status transition must add a new audit row for the same complaint."""
    admin = make_fast_user(seeded_db, email="audit.mover@campus.edu", role_code="ADMIN")
    admin_token = auth_header(user_token(seeded_db, admin))
    user = make_fast_user(seeded_db, email="audit.src@campus.edu")
    body = create_complaint(client, user_token(seeded_db, user), seeded_db)

    before = client.get(
        AUDIT, params={"entity_id": body["id"]}, headers=admin_token
    ).json()["total"]
    moved = client.patch(
        f"/api/v1/complaints/{body['id']}/status",
        json={"status": "IN_PROGRESS"},
        headers=admin_token,
    )
    assert moved.status_code == 200, moved.text
    after = client.get(
        AUDIT, params={"entity_id": body["id"]}, headers=admin_token
    ).json()["total"]
    assert after > before
