"""Phase 16 tests — first-response tracking (``complaints.first_response_at``).

Pins the rule chosen for "first response": the earliest management action the
*reporter* can actually see — a status transition, a resolution, or a public
(non-internal) comment written by STAFF / DEPARTMENT_HEAD / ADMIN. Bare
assignment is internal dispatch and internal notes are hidden from the reporter,
so neither counts; a reporter's own activity never counts either. The timestamp
is written once, never overwritten, and the analytics overview averages it.
"""

from __future__ import annotations

from tests.helpers import auth_header
from tests.test_complaint_mgmt import create_complaint, make_fast_user, user_token

ANALYTICS = "/api/v1/analytics/overview"


def _staff(session, email: str, department_code: str = "IT_PORTAL"):
    """An IT & Portal staffer by default — the department ``create_payload`` uses."""
    return make_fast_user(
        session, email=email, role_code="STAFF", department_code=department_code
    )


def _head_token(session, email: str, department_code: str = "IT_PORTAL") -> str:
    """DEPARTMENT_HEAD analytics viewer — the default payload files under IT_PORTAL."""
    from tests.test_complaint_mgmt import user_token as _user_token

    head = make_fast_user(
        session, email=email, role_code="DEPARTMENT_HEAD", department_code=department_code
    )
    return _user_token(session, head)


def _detail(client, token, complaint_id: str) -> dict:
    response = client.get(
        f"/api/v1/complaints/{complaint_id}", headers=auth_header(token)
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_new_complaint_has_no_first_response(client, seeded_db):
    """Creation alone is not a response — nobody has answered the reporter yet."""
    reporter = make_fast_user(seeded_db, email="fr.new@campus.edu", role_code="FACULTY")
    token = user_token(seeded_db, reporter)
    complaint = create_complaint(client, token, seeded_db)

    assert complaint["first_response_at"] is None
    assert _detail(client, token, complaint["id"])["first_response_at"] is None


def test_status_transition_stamps_first_response_once(client, seeded_db):
    reporter = make_fast_user(
        seeded_db, email="fr.status@campus.edu", role_code="FACULTY"
    )
    token = user_token(seeded_db, reporter)
    staff_token = user_token(seeded_db, _staff(seeded_db, "fr.status.staff@campus.edu"))
    cid = create_complaint(client, token, seeded_db)["id"]

    started = client.patch(
        f"/api/v1/complaints/{cid}/status",
        json={"status": "IN_PROGRESS", "comment": "Technician dispatched."},
        headers=auth_header(staff_token),
    )
    assert started.status_code == 200, started.text
    first = started.json()["first_response_at"]
    assert first is not None

    # A later response must not move the original timestamp.
    resolved = client.post(
        f"/api/v1/complaints/{cid}/resolve",
        json={"comment": "Replaced the unit."},
        headers=auth_header(staff_token),
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["first_response_at"] == first
    assert _detail(client, token, cid)["first_response_at"] == first


def test_assignment_does_not_stamp_first_response(client, seeded_db):
    """Auto-assignment is internal dispatch, not a reply to the reporter."""
    reporter = make_fast_user(
        seeded_db, email="fr.assign@campus.edu", role_code="FACULTY"
    )
    token = user_token(seeded_db, reporter)
    staff_token = user_token(seeded_db, _staff(seeded_db, "fr.assign.staff@campus.edu"))
    # Auto-assignment picks candidates from the department the *category* routes to
    # (the default payload classifies as CLASSROOM_MALFUNCTION -> CLASSROOM
    # MAINTENANCE), so that department needs an active staff member to succeed.
    _staff(seeded_db, "fr.assign.candidate@campus.edu", "CLASSROOM_MAINTENANCE")
    cid = create_complaint(client, token, seeded_db)["id"]

    assigned = client.post(
        f"/api/v1/complaints/{cid}/assign", json={}, headers=auth_header(staff_token)
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "ASSIGNED"
    assert assigned.json()["first_response_at"] is None


def test_public_staff_comment_stamps_first_response(client, seeded_db):
    """A public comment is literally the reporter's first sight of a reply."""
    reporter = make_fast_user(
        seeded_db, email="fr.comment@campus.edu", role_code="FACULTY"
    )
    token = user_token(seeded_db, reporter)
    staff_token = user_token(
        seeded_db, _staff(seeded_db, "fr.comment.staff@campus.edu")
    )
    cid = create_complaint(client, token, seeded_db)["id"]

    posted = client.post(
        f"/api/v1/complaints/{cid}/comments",
        json={"body": "We are looking into this today."},
        headers=auth_header(staff_token),
    )
    assert posted.status_code == 201, posted.text
    assert _detail(client, token, cid)["first_response_at"] is not None


def test_internal_note_does_not_stamp_first_response(client, seeded_db):
    """Internal notes are hidden from the reporter, so they are not a response."""
    reporter = make_fast_user(
        seeded_db, email="fr.internal@campus.edu", role_code="FACULTY"
    )
    token = user_token(seeded_db, reporter)
    staff_token = user_token(
        seeded_db, _staff(seeded_db, "fr.internal.staff@campus.edu")
    )
    cid = create_complaint(client, token, seeded_db)["id"]

    posted = client.post(
        f"/api/v1/complaints/{cid}/comments",
        json={"body": "INTERNAL: awaiting RMA.", "is_internal": True},
        headers=auth_header(staff_token),
    )
    assert posted.status_code == 201, posted.text
    assert posted.json()["is_internal"] is True
    assert _detail(client, token, cid)["first_response_at"] is None


def test_reporter_comment_does_not_stamp_first_response(client, seeded_db):
    """The reporter's own words are not a staff response."""
    reporter = make_fast_user(
        seeded_db, email="fr.reporter@campus.edu", role_code="FACULTY"
    )
    token = user_token(seeded_db, reporter)
    staff_token = user_token(
        seeded_db, _staff(seeded_db, "fr.reporter.staff@campus.edu")
    )
    cid = create_complaint(client, token, seeded_db)["id"]

    own = client.post(
        f"/api/v1/complaints/{cid}/comments",
        json={"body": "Any update please?"},
        headers=auth_header(token),
    )
    assert own.status_code == 201, own.text
    assert _detail(client, token, cid)["first_response_at"] is None

    # ...and the first staff reply still stamps it.
    client.post(
        f"/api/v1/complaints/{cid}/comments",
        json={"body": "Engineer booked for tomorrow 10am."},
        headers=auth_header(staff_token),
    )
    assert _detail(client, token, cid)["first_response_at"] is not None


def test_first_response_does_not_disturb_existing_lifecycle(client, seeded_db):
    """Status history / resolved_at / status keep behaving exactly as before."""
    reporter = make_fast_user(
        seeded_db, email="fr.lifecycle@campus.edu", role_code="FACULTY"
    )
    token = user_token(seeded_db, reporter)
    staff_token = user_token(
        seeded_db, _staff(seeded_db, "fr.lifecycle.staff@campus.edu")
    )
    cid = create_complaint(client, token, seeded_db)["id"]

    history = client.get(
        f"/api/v1/complaints/{cid}/status-history", headers=auth_header(token)
    ).json()
    assert [row["to_status"] for row in history] == ["SUBMITTED"]

    resolved = client.post(
        f"/api/v1/complaints/{cid}/resolve", headers=auth_header(staff_token)
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["status"] == "RESOLVED"
    assert body["resolved_at"] is not None
    # The resolution itself is reporter-visible, so it is a valid first response.
    assert body["first_response_at"] is not None

    history = client.get(
        f"/api/v1/complaints/{cid}/status-history", headers=auth_header(token)
    ).json()
    assert [row["to_status"] for row in history] == ["SUBMITTED", "RESOLVED"]


def test_analytics_averages_first_response_hours(client, seeded_db):
    """No qualifying responses → null; with responses → a real average."""
    reporter = make_fast_user(seeded_db, email="fr.ana@campus.edu", role_code="FACULTY")
    token = user_token(seeded_db, reporter)
    staff_token = user_token(seeded_db, _staff(seeded_db, "fr.ana.staff@campus.edu"))

    ids = [create_complaint(client, token, seeded_db)["id"] for _ in range(2)]

    before = client.get(ANALYTICS, headers=auth_header(_head_token(seeded_db, "fr.ana.head@campus.edu"))).json()
    assert before["avg_first_response_hours"] is None

    for cid in ids:
        patched = client.patch(
            f"/api/v1/complaints/{cid}/status",
            json={"status": "IN_PROGRESS"},
            headers=auth_header(staff_token),
        )
        assert patched.status_code == 200, patched.text

    after = client.get(ANALYTICS, headers=auth_header(_head_token(seeded_db, "fr.ana.head2@campus.edu"))).json()
    assert isinstance(after["avg_first_response_hours"], float)
    assert after["avg_first_response_hours"] >= 0

