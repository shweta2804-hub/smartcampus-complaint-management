"""Phase 14 tests — dashboard RBAC and aggregation (restored).

Dashboards reuse the complaint-list RBAC scope, so a student sees only their
own numbers, staff see their department work queue (assigned_to = me), and
ADMIN sees everything. All data is produced through the real complaint API.
"""

from __future__ import annotations

from tests.helpers import auth_header
from tests.test_complaint_mgmt import create_complaint, make_fast_user, user_token

DASH = "/api/v1/dashboard"


def test_dashboard_requires_authentication(client, seeded_db):
    assert client.get(f"{DASH}/student").status_code == 401
    assert client.get(f"{DASH}/staff").status_code == 401
    assert client.get(f"{DASH}/admin").status_code == 401


def test_student_dashboard_counts_own_complaints_only(client, seeded_db):
    alice = make_fast_user(seeded_db, email="dash.alice@campus.edu")
    bob = make_fast_user(seeded_db, email="dash.bob@campus.edu")
    create_complaint(client, user_token(seeded_db, alice), seeded_db)
    create_complaint(client, user_token(seeded_db, alice), seeded_db)
    create_complaint(client, user_token(seeded_db, bob), seeded_db)

    body = client.get(
        f"{DASH}/student", headers=auth_header(user_token(seeded_db, alice))
    ).json()
    assert body["total"] == 2
    assert body["open"] == 2 and body["resolved"] == 0
    assert isinstance(body["sla_risk"], list)


def test_student_dashboard_resolved_count(client, seeded_db):
    admin = make_fast_user(seeded_db, email="dash.res.admin@campus.edu", role_code="ADMIN")
    admin_token = auth_header(user_token(seeded_db, admin))
    user = make_fast_user(seeded_db, email="dash.res.user@campus.edu")
    body = create_complaint(client, user_token(seeded_db, user), seeded_db)

    moved = client.patch(
        f"/api/v1/complaints/{body['id']}/status",
        json={"status": "IN_PROGRESS"},
        headers=admin_token,
    )
    assert moved.status_code == 200, moved.text
    resolved = client.post(
        f"/api/v1/complaints/{body['id']}/resolve", headers=admin_token
    )
    assert resolved.status_code == 200, resolved.text

    dash = client.get(
        f"{DASH}/student", headers=auth_header(user_token(seeded_db, user))
    ).json()
    assert dash["total"] == 1
    assert dash["resolved"] == 1 and dash["open"] == 0


def test_staff_dashboard_scopes_to_assignee(client, seeded_db):
    """staff/dashboard is the caller's work queue: assigned_to = me."""
    admin = make_fast_user(seeded_db, email="dash.st.admin@campus.edu", role_code="ADMIN")
    admin_token = auth_header(user_token(seeded_db, admin))
    staff = make_fast_user(
        seeded_db, email="dash.staff@campus.edu", role_code="STAFF",
        department_code="IT_PORTAL",
    )
    other_staff = make_fast_user(
        seeded_db, email="dash.staff2@campus.edu", role_code="STAFF",
        department_code="IT_PORTAL",
    )
    reporter = make_fast_user(seeded_db, email="dash.st.reporter@campus.edu")
    mine = create_complaint(client, user_token(seeded_db, reporter), seeded_db)
    theirs = create_complaint(client, user_token(seeded_db, reporter), seeded_db)

    for target, cid in ((staff, mine), (other_staff, theirs)):
        assigned = client.post(
            f"/api/v1/complaints/{cid['id']}/assign",
            json={"assignee_id": str(target.id)},
            headers=admin_token,
        )
        assert assigned.status_code == 200, assigned.text

    body = client.get(
        f"{DASH}/staff", headers=auth_header(user_token(seeded_db, staff))
    ).json()
    assert body["total"] == 1
    assert body["open"] == 1
    assert all(item["id"] != theirs["id"] for item in body["sla_risk"])


def test_admin_dashboard_overview(client, seeded_db):
    admin = make_fast_user(seeded_db, email="dash.adm@campus.edu", role_code="ADMIN")
    admin_token = auth_header(user_token(seeded_db, admin))
    u1 = make_fast_user(seeded_db, email="dash.adm.u1@campus.edu")
    u2 = make_fast_user(seeded_db, email="dash.adm.u2@campus.edu")
    create_complaint(client, user_token(seeded_db, u1), seeded_db)
    create_complaint(client, user_token(seeded_db, u2), seeded_db)

    body = client.get(f"{DASH}/admin", headers=admin_token).json()
    assert body["total"] == 2
    assert body["open"] == 2
    assert body["unassigned_open"] == 2
    departments = {row["department"] for row in body["open_by_department"]}
    assert "IT & Portal" in departments
