"""Phase 9 tests — Staff Assignment (engine + API).

Covers the mandated assignment matrix: lowest-active-workload selection
(including the "current staff has 3+ open → new staff picked" balance case),
deterministic tie-breaking, no-eligible-staff handling, wrong-department
rejection, RBAC (student/other-department/unauthenticated), history + audit
behaviour, and the end-to-end create → assign → resolve workflow.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.complaint import AssignmentHistory, ComplaintStatusHistory
from app.smart.assignment_engine import AssignmentEngine, StaffCandidate
from tests.helpers import auth_header
from tests.test_complaint_mgmt import (
    cat_id,
    create_complaint,
    dept_id,
    make_fast_user,
    user_token,
)

CP = "/api/v1/complaints"
WORKLOAD = "/api/v1/staff/workload"

engine = AssignmentEngine()


def _make_world(seeded_db, *, with_category: bool = True):
    """Student + department head + two IT_PORTAL staff members."""
    student = make_fast_user(seeded_db, email="asg.student@campus.edu")
    head = make_fast_user(
        seeded_db, email="asg.head@campus.edu", role_code="DEPARTMENT_HEAD",
        department_code="IT_PORTAL",
    )
    staff_a = make_fast_user(
        seeded_db, email="asg.staff.a@campus.edu", role_code="STAFF",
        department_code="IT_PORTAL",
    )
    staff_b = make_fast_user(
        seeded_db, email="asg.staff.b@campus.edu", role_code="STAFF",
        department_code="IT_PORTAL",
    )
    return student, head, staff_a, staff_b


def _assign(client, token, complaint_id, payload):
    return client.post(
        f"{CP}/{complaint_id}/assign", json=payload, headers=auth_header(token)
    )


def _auto(client, token, complaint_id, notes=None):
    return _assign(client, token, complaint_id, {} if notes is None else {"notes": notes})


def _manual(client, token, complaint_id, staff, notes=None):
    payload = {"assignee_id": str(staff.id)}
    if notes is not None:
        payload["notes"] = notes
    return _assign(client, token, complaint_id, payload)


# --- pure engine tests (no database) -----------------------------------------


def test_engine_picks_lowest_workload():
    low = StaffCandidate(user_id=uuid.uuid4(), full_name="Low", open_count=0)
    high = StaffCandidate(user_id=uuid.uuid4(), full_name="High", open_count=4)
    result = engine.select([high, low])
    assert result.assignee_id == low.user_id
    assert result.open_count == 0
    assert result.rule == "LOWEST_WORKLOAD"


def test_engine_tie_break_prefers_smallest_user_id():
    """Same workload → smallest user id (string form) wins, deterministically."""
    high_id = StaffCandidate(user_id=uuid.UUID(int=9), full_name="B", open_count=2)
    low_id = StaffCandidate(user_id=uuid.UUID(int=3), full_name="A", open_count=2)
    result = engine.select([high_id, low_id])
    assert result.assignee_id == low_id.user_id
    assert "tie" in result.reason


def test_engine_no_candidates_returns_none():
    result = engine.select([])
    assert result.assignee_id is None
    assert result.rule == "NO_ELIGIBLE_STAFF"


# --- manual assignment --------------------------------------------------------


def test_manual_assignment_sets_assignee_and_status(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, head_token, complaint["id"], staff_a)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assigned_to"]["id"] == str(staff_a.id)
    assert body["status"] == "ASSIGNED"


def test_assignment_records_history_status_trail_and_audit(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, head_token, complaint["id"], staff_a, notes="take this")
    assert response.status_code == 200, response.text

    complaint_id = complaint["id"]
    history = seeded_db.scalars(
        select(AssignmentHistory).where(AssignmentHistory.complaint_id == complaint_id)
    ).all()
    assert len(history) == 1
    assert history[0].assigned_to == staff_a.id
    assert history[0].assigned_by == head.id
    assert history[0].assignment_type == "MANUAL"
    assert history[0].status == "PENDING"
    assert history[0].notes == "take this"

    trail = seeded_db.scalars(
        select(ComplaintStatusHistory).where(
            ComplaintStatusHistory.complaint_id == complaint_id
        )
    ).all()
    pairs = [(row.from_status, row.to_status) for row in trail]
    assert pairs == [(None, "SUBMITTED"), ("SUBMITTED", "ASSIGNED")]

    audit = seeded_db.scalars(
        select(AuditLog).where(
            AuditLog.action == "COMPLAINT.ASSIGN", AuditLog.entity_id == complaint_id
        )
    ).all()
    assert len(audit) == 1
    assert audit[0].user_id == head.id


# --- automatic assignment (routing + workload) --------------------------------


def test_auto_assignment_picks_least_busy_staff(client, seeded_db):
    """Mandated balance case: staff A with 3+ open → auto picks staff B."""
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    it_category = str(cat_id(seeded_db, "IT_PORTAL"))

    # Three open complaints manually assigned to staff A (mandated 3+ case).
    for _ in range(3):
        complaint = create_complaint(
            client, student_token, seeded_db, category_id=it_category
        )
        response = _manual(client, head_token, complaint["id"], staff_a)
        assert response.status_code == 200, response.text

    # A fresh complaint is auto-assigned → must land on staff B (0 open).
    fresh = create_complaint(client, student_token, seeded_db, category_id=it_category)
    response = _auto(client, head_token, fresh["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["assigned_to"]["id"] == str(staff_b.id)
    assert body["status"] == "ASSIGNED"

    history = seeded_db.scalars(
        select(AssignmentHistory).where(AssignmentHistory.complaint_id == fresh["id"])
    ).all()
    assert len(history) == 1
    assert history[0].assignment_type == "AUTO"


def test_auto_assignment_is_deterministic_on_ties(client, seeded_db):
    """Both staff idle → the smaller user id wins, deterministically."""
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    it_category = str(cat_id(seeded_db, "IT_PORTAL"))

    first = create_complaint(client, student_token, seeded_db, category_id=it_category)
    response = _auto(client, head_token, first["id"])
    assert response.status_code == 200, response.text

    expected = min([staff_a, staff_b], key=lambda u: str(u.id))
    assert response.json()["assigned_to"]["id"] == str(expected.id)


def test_pbl_complaint_routes_and_assigns_within_pbl(client, seeded_db):
    """Mandated flow: PBL complaint → PBL Management department + staff."""
    student = make_fast_user(seeded_db, email="asg.pbl.student@campus.edu")
    pbl_head = make_fast_user(
        seeded_db, email="asg.pbl.head@campus.edu", role_code="DEPARTMENT_HEAD",
        department_code="PBL_MANAGEMENT",
    )
    pbl_staff = make_fast_user(
        seeded_db, email="asg.pbl.staff@campus.edu", role_code="STAFF",
        department_code="PBL_MANAGEMENT",
    )
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, pbl_head)

    complaint = create_complaint(
        client,
        student_token,
        seeded_db,
        department_id=str(dept_id(seeded_db, "PBL_MANAGEMENT")),
        category_id=str(cat_id(seeded_db, "PBL_MANAGEMENT")),
    )
    response = _auto(client, head_token, complaint["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["department"]["code"] == "PBL_MANAGEMENT"
    assert body["assigned_to"]["id"] == str(pbl_staff.id)


def test_auto_assignment_without_staff_conflicts(client, seeded_db):
    """A department with no staff members → 409, nothing assigned."""
    student = make_fast_user(seeded_db, email="asg.nostaff@campus.edu")
    admin = make_fast_user(seeded_db, email="asg.nostaff.admin@campus.edu", role_code="ADMIN")
    student_token = user_token(seeded_db, student)
    admin_token = user_token(seeded_db, admin)

    complaint = create_complaint(
        client,
        student_token,
        seeded_db,
        department_id=str(dept_id(seeded_db, "OTHER")),
        category_id=str(cat_id(seeded_db, "OTHER")),
    )
    response = _auto(client, admin_token, complaint["id"])
    assert response.status_code == 409, response.text


# --- rejection paths ----------------------------------------------------------


def test_wrong_department_staff_rejected(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    library_staff = make_fast_user(
        seeded_db, email="asg.wrongdept@campus.edu", role_code="STAFF",
        department_code="LIBRARY",
    )
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, head_token, complaint["id"], library_staff)
    assert response.status_code == 422, response.text
    assert "department" in response.json()["detail"].lower()


def test_inactive_staff_rejected(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    inactive = make_fast_user(
        seeded_db, email="asg.inactive@campus.edu", role_code="STAFF",
        department_code="IT_PORTAL", is_active=False,
    )
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, head_token, complaint["id"], inactive)
    assert response.status_code == 422, response.text


def test_non_staff_assignee_rejected(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, head_token, complaint["id"], student)
    assert response.status_code == 422, response.text
    assert "staff" in response.json()["detail"].lower()


def test_unknown_assignee_rejected(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _assign(
        client, head_token, complaint["id"], {"assignee_id": str(uuid.uuid4())}
    )
    assert response.status_code == 422, response.text


# --- RBAC ---------------------------------------------------------------------


def test_student_cannot_assign(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, student_token, complaint["id"], staff_a)
    assert response.status_code == 403, response.text


def test_staff_of_other_department_cannot_assign(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    library_staff = make_fast_user(
        seeded_db, email="asg.rbac.lib@campus.edu", role_code="STAFF",
        department_code="LIBRARY",
    )
    student_token = user_token(seeded_db, student)
    library_token = user_token(seeded_db, library_staff)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, library_token, complaint["id"], staff_a)
    assert response.status_code == 403, response.text


def test_assign_requires_authentication(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    complaint = create_complaint(client, student_token, seeded_db)

    response = _manual(client, "not-a-token", complaint["id"], staff_a)
    assert response.status_code == 401, response.text


# --- workload endpoint --------------------------------------------------------


def test_department_head_sees_own_department_workload(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    complaint = create_complaint(client, student_token, seeded_db)
    _manual(client, head_token, complaint["id"], staff_a)

    response = client.get(WORKLOAD, headers=auth_header(head_token))
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    it_dept = str(dept_id(seeded_db, "IT_PORTAL"))
    assert all(row["department_id"] == it_dept for row in items)
    by_user = {row["user_id"]: row["open_count"] for row in items}
    assert by_user[str(staff_a.id)] == 1
    assert by_user[str(staff_b.id)] == 0


def test_head_cannot_view_other_department_workload(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    head_token = user_token(seeded_db, head)

    response = client.get(
        WORKLOAD,
        params={"department_id": str(dept_id(seeded_db, "LIBRARY"))},
        headers=auth_header(head_token),
    )
    assert response.status_code == 403, response.text


def test_admin_views_workload_across_departments(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    library_staff = make_fast_user(
        seeded_db, email="asg.wl.lib@campus.edu", role_code="STAFF",
        department_code="LIBRARY",
    )
    admin = make_fast_user(seeded_db, email="asg.wl.admin@campus.edu", role_code="ADMIN")
    admin_token = user_token(seeded_db, admin)

    response = client.get(WORKLOAD, headers=auth_header(admin_token))
    assert response.status_code == 200, response.text
    department_ids = {row["department_id"] for row in response.json()["items"]}
    assert str(dept_id(seeded_db, "IT_PORTAL")) in department_ids
    assert str(dept_id(seeded_db, "LIBRARY")) in department_ids

    filtered = client.get(
        WORKLOAD,
        params={"department_id": str(dept_id(seeded_db, "LIBRARY"))},
        headers=auth_header(admin_token),
    )
    assert filtered.status_code == 200, filtered.text
    assert all(
        row["department_id"] == str(dept_id(seeded_db, "LIBRARY"))
        for row in filtered.json()["items"]
    )


def test_workload_requires_authentication(client, seeded_db):
    response = client.get(WORKLOAD)
    assert response.status_code == 401, response.text


def test_workload_forbidden_for_student(client, seeded_db):
    student = make_fast_user(seeded_db, email="asg.wl.student@campus.edu")
    response = client.get(WORKLOAD, headers=auth_header(user_token(seeded_db, student)))
    assert response.status_code == 403, response.text


def test_workload_counts_only_open_complaints(client, seeded_db):
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    staff_token = user_token(seeded_db, staff_a)
    complaint = create_complaint(client, student_token, seeded_db)
    _manual(client, head_token, complaint["id"], staff_a)

    before = client.get(WORKLOAD, headers=auth_header(head_token)).json()["items"]
    assert {r["user_id"]: r["open_count"] for r in before}[str(staff_a.id)] == 1

    resolved = client.post(
        f"{CP}/{complaint['id']}/resolve", headers=auth_header(staff_token)
    )
    assert resolved.status_code == 200, resolved.text

    after = client.get(WORKLOAD, headers=auth_header(head_token)).json()["items"]
    assert {r["user_id"]: r["open_count"] for r in after}[str(staff_a.id)] == 0


# --- end-to-end workflow ------------------------------------------------------


def test_end_to_end_create_assign_resolve(client, seeded_db):
    """Student creates → head auto-assigns → staff resolves."""
    student, head, staff_a, staff_b = _make_world(seeded_db)
    student_token = user_token(seeded_db, student)
    head_token = user_token(seeded_db, head)
    staff_token = user_token(seeded_db, staff_a)

    complaint = create_complaint(
        client,
        student_token,
        seeded_db,
        category_id=str(cat_id(seeded_db, "IT_PORTAL")),
    )
    assigned = _auto(client, head_token, complaint["id"])
    assert assigned.status_code == 200, assigned.text
    assignee_id = assigned.json()["assigned_to"]["id"]
    assert assignee_id in {str(staff_a.id), str(staff_b.id)}

    assignee_token = (
        staff_token if assignee_id == str(staff_a.id) else user_token(seeded_db, staff_b)
    )
    resolved = client.post(
        f"{CP}/{complaint['id']}/resolve", headers=auth_header(assignee_token)
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "RESOLVED"
