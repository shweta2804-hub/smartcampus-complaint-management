"""Phase 5 tests — complaint management lifecycle.

Covers the mandated matrix: creation (auth, required fields, protected-field
rejection, reporter integrity), object-level access control (IDOR), detail/list
with filters + pagination, controlled status transitions with append-only
history, comments (public + staff-internal scoping), permitted updates, the
attachment metadata foundation (no binaries in PostgreSQL), and JWT/RBAC
security (inactive users, unauthenticated access).

Runs against the seeded test PostgreSQL via the ``client``/``seeded_db``
fixtures; many users are created through a fast hash-reuse helper so the suite
stays quick.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, text

from tests.helpers import auth_header

CP = "/api/v1/complaints"

_FAST_HASH: str | None = None


def _fast_hash() -> str:
    """One bcrypt hash reused by every test user (drastically faster suite)."""
    global _FAST_HASH
    if _FAST_HASH is None:
        from app.core.security import hash_password

        _FAST_HASH = hash_password("Passw0rd!")
    return _FAST_HASH


def make_fast_user(
    session,
    *,
    email: str,
    role_code: str = "STUDENT",
    department_code: str | None = None,
    is_active: bool = True,
):
    """Create a user directly (reusing one pre-hashed password)."""
    from app.models.identity import Role, User
    from app.models.organization import Department

    role = session.scalar(select(Role).where(Role.code == role_code))
    department = (
        session.scalar(select(Department).where(Department.code == department_code))
        if department_code
        else None
    )
    user = User(
        email=email.lower(),
        full_name=f"Test {role_code}",
        password_hash=_fast_hash(),
        role_id=role.id,
        department_id=department.id if department else None,
        is_active=is_active,
    )
    session.add(user)
    session.flush()
    return user


def user_token(session, user) -> str:
    from app.core.security import create_access_token

    token, _ = create_access_token(user.id)
    return token


def dept_id(session, code: str = "IT_PORTAL") -> uuid.UUID:
    from app.models.organization import Department

    return session.scalar(select(Department.id).where(Department.code == code))


def cat_id(session, code: str = "IT_PORTAL") -> uuid.UUID:
    from app.models.organization import ComplaintCategory

    return session.scalar(select(ComplaintCategory.id).where(ComplaintCategory.code == code))


def create_payload(session, **overrides) -> dict:
    payload = {
        "title": "AC not cooling in D204",
        "description": "The air conditioner in laboratory D204 is leaking and makes studying impossible.",
        "location": "D204",
        "department_id": str(dept_id(session)),
    }
    payload.update(overrides)
    return {k: v for k, v in payload.items() if v is not None}


def create_complaint(client, token, session, **overrides) -> dict:
    response = client.post(CP, json=create_payload(session, **overrides), headers=auth_header(token))
    assert response.status_code == 201, response.text
    return response.json()
# --- COMPLAINT CREATION -----------------------------------------------------


def test_create_complaint_authenticated_success(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.create@campus.edu")
    token = user_token(seeded_db, user)

    body = create_complaint(client, token, seeded_db)

    assert body["ticket_number"].startswith("SC-")
    assert body["status"] == "SUBMITTED"
    assert body["priority"] == "MEDIUM"
    assert body["severity"] == "MEDIUM"
    assert body["reporter"]["id"] == str(user.id)
    assert body["department"]["code"] == "IT_PORTAL"
    assert body["location"] == "D204"
    # Phase 8: the priority engine fills the score when the reporter did not
    # pick a priority (severity MEDIUM=1 + category risk → small positive score).
    assert body["priority_score"] is not None
    assert 0 < float(body["priority_score"]) <= 100


def test_create_complaint_explicit_priority_wins(client, seeded_db):
    """An explicitly chosen priority is never overwritten; the engine is skipped."""
    user = make_fast_user(seeded_db, email="comp.prio@campus.edu")
    token = user_token(seeded_db, user)

    body = create_complaint(client, token, seeded_db, priority="CRITICAL")

    assert body["priority"] == "CRITICAL"
    assert body["priority_score"] is None  # engine did not run for explicit input


def test_create_complaint_reporter_from_authenticated_user(client, seeded_db):
    attacker = make_fast_user(seeded_db, email="comp.org@campus.edu")
    victim = make_fast_user(seeded_db, email="comp.victim@campus.edu")
    token = user_token(seeded_db, attacker)

    # Any attempt to pass reported_by is rejected before it reaches the ORM.
    response = client.post(
        CP,
        json=create_payload(seeded_db, reported_by=str(victim.id)),
        headers=auth_header(token),
    )
    assert response.status_code == 422

    body = create_complaint(client, token, seeded_db)
    assert body["reporter"]["id"] == str(attacker.id)


def test_create_complaint_unauthenticated_rejected(client, seeded_db):
    response = client.post(CP, json=create_payload(seeded_db))
    assert response.status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": None},
        {"title": "   "},
        {"description": None},
        {"description": "  "},
    ],
)
def test_create_complaint_required_fields_validated(client, seeded_db, overrides):
    user = make_fast_user(seeded_db, email="comp.required@campus.edu")
    token = user_token(seeded_db, user)
    payload = create_payload(seeded_db, **overrides)
    response = client.post(CP, json=payload, headers=auth_header(token))
    assert response.status_code == 422


def test_create_complaint_invalid_category_rejected(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.badcat@campus.edu")
    token = user_token(seeded_db, user)
    payload = create_payload(seeded_db, category_id=str(uuid.uuid4()))
    response = client.post(CP, json=payload, headers=auth_header(token))
    assert response.status_code == 422
    assert "category" in response.json()["detail"].lower()


def test_create_complaint_invalid_department_rejected(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.baddept@campus.edu")
    token = user_token(seeded_db, user)
    payload = create_payload(seeded_db, department_id=str(uuid.uuid4()))
    response = client.post(CP, json=payload, headers=auth_header(token))
    assert response.status_code == 422


def test_create_complaint_without_department_routes_via_category(client, seeded_db):
    """Blank department -> Phase 9 routing uses the category's department."""
    user = make_fast_user(seeded_db, email="comp.autroute@campus.edu")
    token = user_token(seeded_db, user)

    payload = create_payload(
        seeded_db,
        department_id=None,  # dropped by the helper: the student flow omits it
        category_id=str(cat_id(seeded_db, "IT_PORTAL")),
    )
    assert "department_id" not in payload

    response = client.post(CP, json=payload, headers=auth_header(token))

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["department"]["code"] == "IT_PORTAL"


def test_create_complaint_without_department_or_category_is_routed(client, seeded_db):
    """The plain student flow: no category, no department -> engine routes."""
    user = make_fast_user(seeded_db, email="comp.autroute2@campus.edu")
    token = user_token(seeded_db, user)

    payload = create_payload(seeded_db, department_id=None)
    assert "department_id" not in payload

    response = client.post(CP, json=payload, headers=auth_header(token))

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["ticket_number"].startswith("SC-")
    # A real, active department was resolved by the routing engine.
    assert body["department"]["code"]
    assert body["department"]["id"] == str(dept_id(seeded_db, body["department"]["code"]))


@pytest.mark.parametrize("bad_priority", ["URGENT", "CRITICALISH"])
def test_create_complaint_invalid_priority_rejected(client, seeded_db, bad_priority):
    user = make_fast_user(seeded_db, email="comp.badpri@campus.edu")
    token = user_token(seeded_db, user)
    payload = create_payload(seeded_db, priority=bad_priority)
    response = client.post(CP, json=payload, headers=auth_header(token))
    assert response.status_code == 422


def test_create_complaint_protected_fields_forbidden(client, seeded_db):
    """status/priority_score/assigned_to/reported_by are never client-settable."""
    user = make_fast_user(seeded_db, email="comp.prot@campus.edu")
    token = user_token(seeded_db, user)
    payload = create_payload(
        seeded_db,
        status="RESOLVED",
        assigned_to=str(user.id),
        priority_score=99,
        is_duplicate=True,
        ticket_number="SC-FAKE",
    )
    response = client.post(CP, json=payload, headers=auth_header(token))
    assert response.status_code == 422


def test_create_complaint_initial_status_history_and_audit(client, seeded_db):
    from app.models.audit import AuditLog
    from app.models.complaint import ComplaintStatusHistory

    user = make_fast_user(seeded_db, email="comp.hist@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    entries = seeded_db.scalars(
        select(ComplaintStatusHistory).where(
            ComplaintStatusHistory.complaint_id == uuid.UUID(body["id"])
        )
    ).all()
    assert len(entries) == 1
    assert entries[0].from_status is None  # creation marker
    assert entries[0].to_status.value == "SUBMITTED"
    assert entries[0].changed_by == user.id

    audit = seeded_db.scalars(
        select(AuditLog).where(AuditLog.entity_id == body["id"])
    ).all()
    assert any(log.action == "COMPLAINT.CREATE" for log in audit)
# --- ACCESS CONTROL / IDOR --------------------------------------------------


def test_student_can_access_own_complaint(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.own@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    response = client.get(f"{CP}/{body['id']}", headers=auth_header(token))
    assert response.status_code == 200
    assert response.json()["id"] == body["id"]


def test_student_cannot_access_another_student_complaint(client, seeded_db):
    owner = make_fast_user(seeded_db, email="comp.owner@campus.edu")
    attacker = make_fast_user(seeded_db, email="comp.attacker@campus.edu")
    owner_body = create_complaint(client, user_token(seeded_db, owner), seeded_db)
    attacker_token = user_token(seeded_db, attacker)

    get = client.get(f"{CP}/{owner_body['id']}", headers=auth_header(attacker_token))
    assert get.status_code == 403
    # Same protection on the child resources:
    assert (
        client.get(
            f"{CP}/{owner_body['id']}/comments", headers=auth_header(attacker_token)
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"{CP}/{owner_body['id']}/status-history", headers=auth_header(attacker_token)
        ).status_code
        == 403
    )


def test_staff_can_access_department_complaints(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.staff@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    staff_token = user_token(seeded_db, staff)
    # A complaint in the staff member's department:
    body = create_complaint(client, staff_token, seeded_db)

    get = client.get(f"{CP}/{body['id']}", headers=auth_header(staff_token))
    assert get.status_code == 200


def test_staff_of_other_department_cannot_access(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.otherstaff@campus.edu", role_code="STAFF", department_code="LIBRARY"
    )
    staff_token = user_token(seeded_db, staff)
    body = create_complaint(client, staff_token, seeded_db, department_id=str(dept_id(seeded_db, "LIBRARY")))

    # A complaint in another department is invisible to this staff member.
    other = create_complaint(
        client,
        user_token(seeded_db, make_fast_user(seeded_db, email="comp.ot@campus.edu")),
        seeded_db,
    )
    response = client.get(f"{CP}/{other['id']}", headers=auth_header(staff_token))
    assert response.status_code == 403


def test_department_head_restricted_to_own_department(client, seeded_db):
    head = make_fast_user(
        seeded_db, email="comp.head@campus.edu", role_code="DEPARTMENT_HEAD", department_code="IT_PORTAL"
    )
    head_token = user_token(seeded_db, head)

    library = create_complaint(
        client,
        user_token(seeded_db, make_fast_user(seeded_db, email="comp.lib@campus.edu")),
        seeded_db,
        department_id=str(dept_id(seeded_db, "LIBRARY")),
    )
    assert client.get(f"{CP}/{library['id']}", headers=auth_header(head_token)).status_code == 403


def test_admin_can_access_any_complaint(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.admin@campus.edu", role_code="ADMIN")
    admin_token = user_token(seeded_db, admin)
    reporter = make_fast_user(seeded_db, email="comp.rep@campus.edu")
    body = create_complaint(client, user_token(seeded_db, reporter), seeded_db)

    assert client.get(f"{CP}/{body['id']}", headers=auth_header(admin_token)).status_code == 200


def test_student_list_is_scoped_to_own_complaints(client, seeded_db):
    me = make_fast_user(seeded_db, email="comp.scope@campus.edu")
    other = make_fast_user(seeded_db, email="comp.scope2@campus.edu")
    my_token = user_token(seeded_db, me)

    create_complaint(client, my_token, seeded_db, title="My complaint A")
    create_complaint(client, user_token(seeded_db, other), seeded_db, title="Their complaint")

    response = client.get(CP, headers=auth_header(my_token))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "My complaint A"

    # Listing everyone else's complaints through filters is a no-op for students.
    response = client.get(
        f"{CP}?reported_by={other.id}", headers=auth_header(my_token)
    )
    assert response.json()["total"] == 0
# --- DETAILS / LISTING / FILTERS / PAGINATION ---------------------------------


def test_get_complaint_details(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.detail@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    response = client.get(f"{CP}/{body['id']}", headers=auth_header(token))
    detail = response.json()
    assert detail["title"] == "AC not cooling in D204"
    assert detail["description"].startswith("The air conditioner")
    assert detail["location"] == "D204"
    # Phase 7 auto-classifies when no explicit category was chosen; the seeded
    # "AC"/air-conditioner keywords vote CLASSROOM_MALFUNCTION.
    assert detail["category"] is not None
    assert detail["category"]["code"] == "CLASSROOM_MALFUNCTION"
    assert detail["attachments"] == []
    assert detail["reporter"]["id"] == str(user.id)


def test_get_complaint_invalid_id_404(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.noid@campus.edu", role_code="ADMIN")
    token = user_token(seeded_db, admin)
    response = client.get(f"{CP}/{uuid.uuid4()}", headers=auth_header(token))
    assert response.status_code == 404
    assert response.json()["detail"] == "Complaint not found."


def test_list_complaints_requires_auth(client):
    assert client.get(CP).status_code == 401


def test_list_complaints_pagination(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.page@campus.edu", role_code="ADMIN")
    token = user_token(seeded_db, admin)
    for i in range(3):
        create_complaint(client, token, seeded_db, title=f"Paging complaint {i}")

    page1 = client.get(f"{CP}?page=1&limit=2", headers=auth_header(token)).json()
    assert page1["total"] == 3
    assert page1["pages"] == 2
    assert len(page1["items"]) == 2

    page2 = client.get(f"{CP}?page=2&limit=2", headers=auth_header(token)).json()
    assert len(page2["items"]) == 1


def test_list_complaints_filter_by_status(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.fstat@campus.edu", role_code="ADMIN")
    token = user_token(seeded_db, admin)
    create_complaint(client, token, seeded_db, title="Resolve me")
    resolved = create_complaint(client, token, seeded_db, title="Already resolved")
    client.patch(
        f"{CP}/{resolved['id']}/status",
        json={"status": "RESOLVED", "comment": "Fixed."},
        headers=auth_header(token),
    )

    body = client.get(f"{CP}?status=RESOLVED", headers=auth_header(token)).json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "Already resolved"


def test_list_complaints_filter_by_department_and_category(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.fdept@campus.edu", role_code="ADMIN")
    token = user_token(seeded_db, admin)
    it = create_complaint(
        client, token, seeded_db,
        category_id=str(cat_id(seeded_db, "IT_PORTAL")),
    )
    library = create_complaint(
        client, token, seeded_db,
        title="Library noise",
        department_id=str(dept_id(seeded_db, "LIBRARY")),
        category_id=str(cat_id(seeded_db, "LIBRARY")),
    )

    by_dept = client.get(
        f"{CP}?department_id={dept_id(seeded_db, 'IT_PORTAL')}", headers=auth_header(token)
    ).json()
    assert by_dept["total"] == 1
    assert by_dept["items"][0]["id"] == it["id"]

    by_cat = client.get(
        f"{CP}?category_id={cat_id(seeded_db, 'LIBRARY')}", headers=auth_header(token)
    ).json()
    assert by_cat["total"] == 1
    assert by_cat["items"][0]["id"] == library["id"]
def test_list_complaints_filter_by_reporter_and_date_range(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.frep@campus.edu", role_code="ADMIN")
    token = user_token(seeded_db, admin)
    reporter = make_fast_user(seeded_db, email="comp.frepuser@campus.edu")
    reporter_token = user_token(seeded_db, reporter)

    mine = create_complaint(client, reporter_token, seeded_db, title="Reporter's own")
    create_complaint(client, token, seeded_db, title="Admin's own")

    by_reporter = client.get(
        f"{CP}?reported_by={reporter.id}", headers=auth_header(token)
    ).json()
    assert by_reporter["total"] == 1
    assert by_reporter["items"][0]["id"] == mine["id"]

    now = datetime.now(timezone.utc)
    # Use Z suffix instead of +00:00 to avoid URL encoding issues with '+'
    created_from = (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    created_to = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    resp = client.get(
        f"{CP}?created_from={created_from}&created_to={created_to}",
        headers=auth_header(token),
    )
    body = resp.json()
    assert body["total"] == 2


def test_list_complaints_filter_by_priority_and_severity(client, seeded_db):
    admin = make_fast_user(seeded_db, email="comp.fsev@campus.edu", role_code="ADMIN")
    token = user_token(seeded_db, admin)
    create_complaint(client, token, seeded_db, severity="HIGH", priority="CRITICAL")
    create_complaint(client, token, seeded_db, title="Low", severity="LOW", priority="LOW")

    high = client.get(f"{CP}?severity=HIGH", headers=auth_header(token)).json()
    assert high["total"] == 1

    critical = client.get(f"{CP}?priority=CRITICAL", headers=auth_header(token)).json()
    assert critical["total"] == 1


def test_list_complaints_invalid_pagination_params_422(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.pag@campus.edu")
    token = user_token(seeded_db, user)
    assert client.get(f"{CP}?limit=0", headers=auth_header(token)).status_code == 422
    assert client.get(f"{CP}?limit=500", headers=auth_header(token)).status_code == 422
    assert client.get(f"{CP}?page=0", headers=auth_header(token)).status_code == 422
# --- STATUS TRANSITIONS ------------------------------------------------------


def test_authorized_status_update_succeeds_with_history(client, seeded_db):
    from app.models.complaint import ComplaintStatusHistory

    staff = make_fast_user(
        seeded_db, email="comp.staffst@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    staff_token = user_token(seeded_db, staff)
    body = create_complaint(client, staff_token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}/status",
        json={"status": "IN_PROGRESS", "comment": "Investigating"},
        headers=auth_header(staff_token),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "IN_PROGRESS"

    entries = seeded_db.scalars(
        select(ComplaintStatusHistory)
        .where(ComplaintStatusHistory.complaint_id == uuid.UUID(body["id"]))
        .order_by(ComplaintStatusHistory.created_at)
    ).all()
    assert [e.to_status.value for e in entries] == ["SUBMITTED", "IN_PROGRESS"]
    assert entries[-1].from_status.value == "SUBMITTED"
    assert entries[-1].changed_by == staff.id
    assert entries[-1].comment == "Investigating"


def test_status_history_endpoint_reports_actor(client, seeded_db):
    student = make_fast_user(seeded_db, email="comp.histview@campus.edu")
    staff = make_fast_user(
        seeded_db, email="comp.histstaff@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    staff_token = user_token(seeded_db, staff)
    student_token = user_token(seeded_db, student)

    body = create_complaint(client, student_token, seeded_db)
    client.patch(
        f"{CP}/{body['id']}/status",
        json={"status": "IN_PROGRESS"},
        headers=auth_header(staff_token),
    )

    history = client.get(
        f"{CP}/{body['id']}/status-history", headers=auth_header(student_token)
    ).json()
    assert len(history) == 2
    assert history[0]["from_status"] is None
    assert history[0]["to_status"] == "SUBMITTED"
    assert history[1]["to_status"] == "IN_PROGRESS"
    assert history[1]["changed_by_name"] == "Test STAFF"


def test_unauthorized_status_update_rejected(client, seeded_db):
    student = make_fast_user(seeded_db, email="comp.nost@campus.edu")
    student_token = user_token(seeded_db, student)
    body = create_complaint(client, student_token, seeded_db)

    # Students cannot change status.
    response = client.patch(
        f"{CP}/{body['id']}/status",
        json={"status": "IN_PROGRESS"},
        headers=auth_header(student_token),
    )
    assert response.status_code == 403

    # Staff outside the complaint's department cannot either.
    other_staff = make_fast_user(
        seeded_db, email="comp.nost2@campus.edu", role_code="STAFF", department_code="LIBRARY"
    )
    response = client.patch(
        f"{CP}/{body['id']}/status",
        json={"status": "IN_PROGRESS"},
        headers=auth_header(user_token(seeded_db, other_staff)),
    )
    assert response.status_code == 403


def test_invalid_status_value_rejected(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.invst@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}/status",
        json={"status": "NOT_A_STATUS"},
        headers=auth_header(token),
    )
    assert response.status_code == 422


def test_noop_status_change_rejected(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.noop@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}/status",
        json={"status": "SUBMITTED"},
        headers=auth_header(token),
    )
    assert response.status_code == 422
    assert "already" in response.json()["detail"].lower()
def test_resolve_complaint_sets_resolved_at_and_history(client, seeded_db):
    from app.models.complaint import ComplaintStatusHistory

    staff = make_fast_user(
        seeded_db, email="comp.resolve@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    response = client.post(
        f"{CP}/{body['id']}/resolve",
        json={"comment": "Fixed the AC."},
        headers=auth_header(token),
    )
    assert response.status_code == 200
    resolved = response.json()
    assert resolved["status"] == "RESOLVED"
    assert resolved["resolved_at"] is not None

    entries = seeded_db.scalars(
        select(ComplaintStatusHistory)
        .where(ComplaintStatusHistory.complaint_id == uuid.UUID(body["id"]))
    ).all()
    assert [e.to_status.value for e in entries] == ["SUBMITTED", "RESOLVED"]
    assert entries[-1].comment == "Fixed the AC."
    assert entries[-1].changed_by == staff.id


def test_resolve_already_resolved_complaint_rejected(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.doubleres@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)
    client.post(f"{CP}/{body['id']}/resolve", headers=auth_header(token))

    again = client.post(f"{CP}/{body['id']}/resolve", headers=auth_header(token))
    assert again.status_code == 422


def test_student_cannot_resolve(client, seeded_db):
    student = make_fast_user(seeded_db, email="comp.noresolve@campus.edu")
    token = user_token(seeded_db, student)
    body = create_complaint(client, token, seeded_db)

    response = client.post(f"{CP}/{body['id']}/resolve", headers=auth_header(token))
    assert response.status_code == 403


def test_full_workflow_student_creates_staff_sees_resolves(client, seeded_db):
    """Mandated end-to-end workflow: student creates → staff sees → resolves.

    Also guards the resolution timestamp: ``resolved_at`` must be stamped at
    resolution time (strictly after the complaint was created), never at module
    import time.
    """
    student = make_fast_user(seeded_db, email="comp.workflow@campus.edu")
    staff = make_fast_user(
        seeded_db,
        email="comp.workflowstaff@campus.edu",
        role_code="STAFF",
        department_code="IT_PORTAL",
    )
    student_token = user_token(seeded_db, student)
    staff_token = user_token(seeded_db, staff)

    # 1) Student creates the complaint.
    created = create_complaint(client, student_token, seeded_db)
    created_at = datetime.fromisoformat(created["created_at"].replace("Z", "+00:00"))

    # 2) Staff sees it in their department-scoped list.
    staff_list = client.get(CP, headers=auth_header(staff_token)).json()
    assert any(item["id"] == created["id"] for item in staff_list["items"])

    # 3) Staff resolves it with a closing note.
    resolved = client.post(
        f"{CP}/{created['id']}/resolve",
        json={"comment": "AC unit serviced."},
        headers=auth_header(staff_token),
    )
    assert resolved.status_code == 200
    resolved_body = resolved.json()
    assert resolved_body["status"] == "RESOLVED"
    resolved_at = datetime.fromisoformat(
        resolved_body["resolved_at"].replace("Z", "+00:00")
    )
    assert resolved_at > created_at  # stamped at resolution time, not import time

    # 4) The student sees the resolved state and the append-only history.
    detail = client.get(f"{CP}/{created['id']}", headers=auth_header(student_token)).json()
    assert detail["status"] == "RESOLVED"
    assert detail["ticket_number"] == created["ticket_number"]

    history = client.get(
        f"{CP}/{created['id']}/status-history", headers=auth_header(student_token)
    ).json()
    assert [entry["to_status"] for entry in history] == ["SUBMITTED", "RESOLVED"]
    assert history[-1]["changed_by_name"] == "Test STAFF"


def test_complaint_update_preserves_status_history(client, seeded_db):
    from app.models.complaint import ComplaintStatusHistory

    staff = make_fast_user(
        seeded_db, email="comp.keehist@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)
    client.patch(
        f"{CP}/{body['id']}/status", json={"status": "ASSIGNED"}, headers=auth_header(token)
    )

    update = client.patch(
        f"{CP}/{body['id']}",
        json={"location": "D106"},
        headers=auth_header(token),
    )
    assert update.status_code == 200

    count = seeded_db.scalar(
        select(func.count(ComplaintStatusHistory.id)).where(
            ComplaintStatusHistory.complaint_id == uuid.UUID(body["id"])
        )
    )
    assert count == 2  # SUBMITTED + ASSIGNED — the update never touched history
# --- COMMENTS ----------------------------------------------------------------


def test_authorized_comment_succeeds(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.comment@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    response = client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "Please prioritise this, it is very warm."},
        headers=auth_header(token),
    )
    assert response.status_code == 201
    comment = response.json()
    assert comment["body"] == "Please prioritise this, it is very warm."
    assert comment["author"]["id"] == str(user.id)
    assert comment["is_internal"] is False
    assert comment["complaint_id"] == body["id"]


def test_unauthorized_comment_rejected(client, seeded_db):
    owner = make_fast_user(seeded_db, email="comp.cowner@campus.edu")
    attacker = make_fast_user(seeded_db, email="comp.catk@campus.edu")
    body = create_complaint(client, user_token(seeded_db, owner), seeded_db)

    response = client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "Intruder note"},
        headers=auth_header(user_token(seeded_db, attacker)),
    )
    assert response.status_code == 403


def test_invalid_comment_rejected(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.cbad@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    empty = client.post(
        f"{CP}/{body['id']}/comments", json={"body": "   "}, headers=auth_header(token)
    )
    assert empty.status_code == 422
    missing = client.post(
        f"{CP}/{body['id']}/comments", json={}, headers=auth_header(token)
    )
    assert missing.status_code == 422


def test_comments_listed_for_own_complaint(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.clist@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)
    client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "First note"},
        headers=auth_header(token),
    )
    client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "Second note"},
        headers=auth_header(token),
    )

    comments = client.get(f"{CP}/{body['id']}/comments", headers=auth_header(token)).json()
    assert len(comments) == 2
    assert [c["body"] for c in comments] == ["First note", "Second note"]
    assert all(c["is_internal"] is False for c in comments)


def test_student_cannot_write_internal_comment(client, seeded_db):
    student = make_fast_user(seeded_db, email="comp.cint@campus.edu")
    token = user_token(seeded_db, student)
    body = create_complaint(client, token, seeded_db)

    response = client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "Secret note", "is_internal": True},
        headers=auth_header(token),
    )
    assert response.status_code == 403


def test_internal_comments_hidden_from_student(client, seeded_db):
    student = make_fast_user(seeded_db, email="comp.chidden@campus.edu")
    staff = make_fast_user(
        seeded_db, email="comp.chiddenst@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    student_token = user_token(seeded_db, student)
    staff_token = user_token(seeded_db, staff)

    body = create_complaint(client, student_token, seeded_db)
    client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "Visible question"},
        headers=auth_header(student_token),
    )
    internal = client.post(
        f"{CP}/{body['id']}/comments",
        json={"body": "Staff-only evaluation", "is_internal": True},
        headers=auth_header(staff_token),
    )
    assert internal.status_code == 201

    student_view = client.get(
        f"{CP}/{body['id']}/comments", headers=auth_header(student_token)
    ).json()
    assert [c["body"] for c in student_view] == ["Visible question"]

    staff_view = client.get(
        f"{CP}/{body['id']}/comments", headers=auth_header(staff_token)
    ).json()
    assert len(staff_view) == 2
    assert any(c["is_internal"] for c in staff_view)


def test_comments_require_auth(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.cauth@campus.edu")
    body = create_complaint(client, user_token(seeded_db, user), seeded_db)
    assert client.get(f"{CP}/{body['id']}/comments").status_code == 401
# --- UPDATES -----------------------------------------------------------------


def test_staff_can_update_permitted_fields(client, seeded_db):
    from app.models.audit import AuditLog

    staff = make_fast_user(
        seeded_db, email="comp.upd@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    cat = cat_id(seeded_db, "IT_PORTAL")
    body = create_complaint(client, token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}",
        json={
            "title": "AC units in D204 faulty",
            "location": "D204 lab",
            "category_id": str(cat),
            "issue": "Air conditioner",
            "affected_users_count": 12,
        },
        headers=auth_header(token),
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["title"] == "AC units in D204 faulty"
    assert updated["location"] == "D204 lab"
    assert updated["category"]["code"] == "IT_PORTAL"
    assert updated["issue"] == "Air conditioner"
    assert updated["affected_users_count"] == 12

    # The mutation was audited.
    audit = seeded_db.scalars(
        select(AuditLog).where(AuditLog.entity_id == body["id"])
    ).all()
    assert any(log.action == "COMPLAINT.UPDATE" for log in audit)


def test_student_cannot_update_complaint(client, seeded_db):
    student = make_fast_user(seeded_db, email="comp.noupd@campus.edu")
    token = user_token(seeded_db, student)
    body = create_complaint(client, token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}", json={"location": "D301"}, headers=auth_header(token)
    )
    assert response.status_code == 403


def test_update_protected_fields_rejected(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.updprot@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    for protected in [
        {"status": "RESOLVED"},
        {"priority": "CRITICAL"},
        {"reported_by": str(staff.id)},
        {"ticket_number": "SC-HACK"},
        {"assigned_to": str(staff.id)},
        {"priority_score": 99},
    ]:
        response = client.patch(
            f"{CP}/{body['id']}", json=protected, headers=auth_header(token)
        )
        assert response.status_code == 422, f"expected 422 for {protected}"


def test_update_invalid_references_rejected(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.updbad@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    bad_cat = client.patch(
        f"{CP}/{body['id']}",
        json={"category_id": str(uuid.uuid4())},
        headers=auth_header(token),
    )
    assert bad_cat.status_code == 422

    bad_dept = client.patch(
        f"{CP}/{body['id']}",
        json={"department_id": str(uuid.uuid4())},
        headers=auth_header(token),
    )
    assert bad_dept.status_code == 422

    null_dept = client.patch(
        f"{CP}/{body['id']}",
        json={"department_id": None},
        headers=auth_header(token),
    )
    assert null_dept.status_code == 422


def test_update_clears_optional_fields_with_null(client, seeded_db):
    staff = make_fast_user(
        seeded_db, email="comp.updnull@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}",
        json={"location": None, "issue": None},
        headers=auth_header(token),
    )
    assert response.status_code == 200
    assert response.json()["location"] is None
    assert response.json()["issue"] is None


def test_department_head_can_update_own_department_complaint(client, seeded_db):
    head = make_fast_user(
        seeded_db, email="comp.headupd@campus.edu", role_code="DEPARTMENT_HEAD", department_code="IT_PORTAL"
    )
    head_token = user_token(seeded_db, head)
    body = create_complaint(client, head_token, seeded_db)

    response = client.patch(
        f"{CP}/{body['id']}", json={"location": "D405"}, headers=auth_header(head_token)
    )
    assert response.status_code == 200
    assert response.json()["location"] == "D405"
# --- ATTACHMENTS (metadata foundation only) ----------------------------------


def test_attachment_metadata_schema_validation():
    """Attachment metadata follows the Phase 2 contract — no binaries, ever."""
    from app.schemas.complaints import AttachmentMeta

    valid = AttachmentMeta(
        file_name="photo.jpg",
        content_type="image/jpeg",
        storage_provider="local",
        object_key="complaints/photo.jpg",
        file_size_bytes=2048,
        sha256_hash="a" * 64,
    )
    assert valid.file_size_bytes == 2048

    with pytest.raises(ValidationError):
        AttachmentMeta(
            file_name="x.jpg",
            content_type="image/jpeg",
            storage_provider="local",
            object_key="k",
            file_size_bytes=-1,  # non-negative enforced
            sha256_hash="a" * 64,
        )
    with pytest.raises(ValidationError):
        AttachmentMeta(
            file_name="x.jpg",
            content_type="image/jpeg",
            storage_provider="local",
            object_key="k",
            file_size_bytes=10,
            sha256_hash="not-a-sha256",
        )
    with pytest.raises(ValidationError):
        # The payload must carry metadata only — raw bytes are not a valid shape.
        AttachmentMeta(
            file_name="",
            content_type="image/jpeg",
            storage_provider="local",
            object_key="k",
            file_size_bytes=10,
            sha256_hash="a" * 64,
        )


def test_attachments_table_has_no_binary_columns(seeded_db):
    """PostgreSQL stores attachment metadata only — proof at the schema level."""
    rows = seeded_db.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'complaint_attachments' AND data_type LIKE '%bytea%'"
        )
    ).all()
    assert rows == []

    binary_types = [
        r[0]
        for r in seeded_db.execute(
            text(
                "SELECT distinct data_type FROM information_schema.columns "
                "WHERE table_name = 'complaint_attachments'"
            )
        ).all()
    ]
    assert "bytea" not in binary_types and "binary" not in binary_types


def test_attachment_metadata_visible_in_complaint_detail(client, seeded_db):
    from app.models.complaint import ComplaintAttachment

    user = make_fast_user(seeded_db, email="comp.att@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    seeded_db.add(
        ComplaintAttachment(
            complaint_id=uuid.UUID(body["id"]),
            uploaded_by=user.id,
            file_name="proof.jpg",
            content_type="image/jpeg",
            storage_provider="local",
            object_key="complaints/proof.jpg",
            file_size_bytes=4096,
            sha256_hash="b" * 64,
        )
    )
    seeded_db.flush()

    detail = client.get(f"{CP}/{body['id']}", headers=auth_header(token)).json()
    assert len(detail["attachments"]) == 1
    meta = detail["attachments"][0]
    assert meta["file_name"] == "proof.jpg"
    assert meta["object_key"] == "complaints/proof.jpg"
    assert meta["file_size_bytes"] == 4096


# --- SECURITY ----------------------------------------------------------------


def test_inactive_user_blocked_from_complaints(client, seeded_db):
    inactive = make_fast_user(
        seeded_db, email="comp.inactive@campus.edu", is_active=False
    )
    token = user_token(seeded_db, inactive)

    assert client.get(CP, headers=auth_header(token)).status_code == 401
    assert client.post(
        CP, json=create_payload(seeded_db), headers=auth_header(token)
    ).status_code == 401


def test_complaint_endpoints_require_auth(client, seeded_db):
    user = make_fast_user(seeded_db, email="comp.needauth@campus.edu")
    body = create_complaint(client, user_token(seeded_db, user), seeded_db)

    assert client.get(f"{CP}/{body['id']}").status_code == 401
    assert client.get(f"{CP}/{body['id']}/status-history").status_code == 401
    assert client.post(
        f"{CP}/{body['id']}/comments", json={"body": "nope"}
    ).status_code == 401


def test_audit_logs_never_carry_password_material(client, seeded_db):
    """Audit entries are metadata-only snapshots of the changed complaint."""
    from app.models.audit import AuditLog

    staff = make_fast_user(
        seeded_db, email="comp.audit@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    token = user_token(seeded_db, staff)
    body = create_complaint(client, token, seeded_db)

    logs = seeded_db.scalars(select(AuditLog)).all()
    assert any(log.action == "COMPLAINT.CREATE" for log in logs)
    for log in logs:
        # Audit snapshots are complaint metadata — never credentials.
        assert "password" not in str(log.new_values or {}).lower()
        assert "hash" not in str(log.new_values or {}).lower()