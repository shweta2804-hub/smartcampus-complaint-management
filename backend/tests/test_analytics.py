"""Phase 15 tests — analytics overview.

Pins the role-scoped numbers (a department head sees their department, admin
sees everything), the deterministic zero-filled daily window, the (label,
count) slice aggregation, the `days` validation and the SLA-health
classification of a freshly resolved complaint.

Access is limited to the same allow-list as the frontend Analytics navigation
(DEPARTMENT_HEAD, ADMIN). STUDENT, FACULTY, STAFF and PBL_COORDINATOR are
refused with 403, so the success-path tests below use DEPARTMENT_HEAD —
which shares the department scoping of STAFF and therefore keeps every
assertion intact.
"""

from __future__ import annotations

from tests.helpers import auth_header
from tests.test_complaint_mgmt import (
    create_complaint,
    make_fast_user,
    user_token,
)

ANALYTICS = "/api/v1/analytics/overview"


def _overview(client, token, **params) -> dict:
    response = client.get(ANALYTICS, params=params or None, headers=auth_header(token))
    assert response.status_code == 200, response.text
    return response.json()


def test_analytics_requires_authentication(client, seeded_db):
    assert client.get(ANALYTICS).status_code == 401


def test_analytics_is_forbidden_for_non_management_roles(client, seeded_db):
    """Only DEPARTMENT_HEAD and ADMIN have an Analytics page."""
    for email, role_code, kwargs in (
        ("ana.noview.student@campus.edu", "STUDENT", {}),
        ("ana.noview.faculty@campus.edu", "FACULTY", {}),
        ("ana.noview.staff@campus.edu", "STAFF", {"department_code": "IT_PORTAL"}),
        ("ana.noview.pbl@campus.edu", "PBL_COORDINATOR", {}),
    ):
        user = make_fast_user(seeded_db, email=email, role_code=role_code, **kwargs)
        response = client.get(ANALYTICS, headers=auth_header(user_token(seeded_db, user)))
        assert response.status_code == 403, f"{role_code}: {response.text}"


def test_analytics_allows_every_role_on_the_nav_allow_list(client, seeded_db):
    for email, role_code in (
        ("ana.allow.head@campus.edu", "DEPARTMENT_HEAD"),
        ("ana.allow.admin@campus.edu", "ADMIN"),
    ):
        user = make_fast_user(seeded_db, email=email, role_code=role_code)
        response = client.get(ANALYTICS, headers=auth_header(user_token(seeded_db, user)))
        assert response.status_code == 200, f"{role_code}: {response.text}"


def _head_token(seeded_db, email: str, department_code: str = "IT_PORTAL") -> str:
    """DEPARTMENT_HEAD viewer — the default payload files under IT_PORTAL."""
    head = make_fast_user(
        seeded_db, email=email, role_code="DEPARTMENT_HEAD", department_code=department_code
    )
    return user_token(seeded_db, head)


def test_analytics_counts_and_slices_for_reporter(client, seeded_db):
    reporter = make_fast_user(seeded_db, email="ana.student@campus.edu", role_code="FACULTY")
    token = user_token(seeded_db, reporter)
    create_complaint(client, token, seeded_db)
    create_complaint(
        client,
        token,
        seeded_db,
        priority="HIGH",
        title="Wifi drops every few minutes in hostel",
        description="The hostel wifi disconnects every few minutes which interrupts online classes and submissions.",
    )

    body = _overview(client, _head_token(seeded_db, "ana.head@campus.edu"))
    assert body["total"] == 2
    assert body["open"] == 2
    assert body["resolved"] == 0
    assert body["escalated"] == 0

    by_priority = {item["priority"]: item["count"] for item in body["by_priority"]}
    # All four buckets are always present (deterministic, zero-filled).
    assert by_priority == {"CRITICAL": 0, "HIGH": 1, "LOW": 0, "MEDIUM": 1}
    assert sum(item["count"] for item in body["by_category"]) == 2
    assert sum(item["count"] for item in body["by_department"]) == 2


def test_analytics_daily_window_is_zero_filled(client, seeded_db):
    reporter = make_fast_user(seeded_db, email="ana.daily@campus.edu", role_code="FACULTY")
    token = user_token(seeded_db, reporter)
    create_complaint(client, token, seeded_db)

    body = _overview(client, _head_token(seeded_db, "ana.daily.head@campus.edu"), days=3)
    assert len(body["daily"]) == 3
    assert sum(day["created"] for day in body["daily"]) >= 1
    assert all(day["resolved"] == 0 for day in body["daily"])


def test_analytics_days_window_is_validated(client, seeded_db):
    token = _head_token(seeded_db, "ana.days.head@campus.edu")
    assert client.get(ANALYTICS, params={"days": 0}, headers=auth_header(token)).status_code == 422
    assert (
        client.get(ANALYTICS, params={"days": 91}, headers=auth_header(token)).status_code == 422
    )
    assert client.get(ANALYTICS, params={"days": 1}, headers=auth_header(token)).status_code == 200


def test_analytics_is_scoped_by_role(client, seeded_db):
    reporter_a = make_fast_user(seeded_db, email="ana.a@campus.edu", role_code="FACULTY")
    token_a = user_token(seeded_db, reporter_a)
    reporter_b = make_fast_user(seeded_db, email="ana.b@campus.edu", role_code="FACULTY")
    create_complaint(client, token_a, seeded_db)
    create_complaint(
        client,
        token_a,
        seeded_db,
        title="Lab PCs infected with malware",
        description="Several lab computers show ransomware messages and cannot be used by students.",
    )

    head = make_fast_user(
        seeded_db, email="ana.head.scoped@campus.edu",
        role_code="DEPARTMENT_HEAD", department_code="IT_PORTAL",
    )
    assert _overview(client, user_token(seeded_db, head))["total"] == 2

    admin = make_fast_user(seeded_db, email="ana.admin@campus.edu", role_code="ADMIN")
    assert _overview(client, user_token(seeded_db, admin))["total"] >= 2

    lonely_head = make_fast_user(
        seeded_db, email="ana.lonely@campus.edu",
        role_code="DEPARTMENT_HEAD", department_code="LIBRARY",
    )
    assert _overview(client, user_token(seeded_db, lonely_head))["total"] == 0


def test_analytics_resolution_and_sla_health(client, seeded_db):
    reporter = make_fast_user(seeded_db, email="ana.resolve@campus.edu", role_code="FACULTY")
    token = user_token(seeded_db, reporter)
    staff = make_fast_user(
        seeded_db,
        email="ana.resolve.staff@campus.edu",
        role_code="STAFF",
        department_code="IT_PORTAL",
    )
    complaint = create_complaint(client, token, seeded_db)

    head_token = _head_token(seeded_db, "ana.resolve.head@campus.edu")
    before = _overview(client, head_token)
    assert before["avg_resolution_hours"] is None

    resolved = client.post(
        f"/api/v1/complaints/{complaint['id']}/resolve",
        headers=auth_header(user_token(seeded_db, staff)),
    )
    assert resolved.status_code == 200, resolved.text

    after = _overview(client, head_token)
    assert after["total"] == 1
    assert after["open"] == 0
    assert after["resolved"] == 1
    assert isinstance(after["avg_resolution_hours"], float)
    assert after["avg_resolution_hours"] >= 0
    # Created seconds ago against a seeded rule measured in hours → on time.
    assert after["sla"]["resolved_on_time"] == 1
    assert after["sla"]["resolved_late"] == 0
    assert after["sla"]["open_overdue"] == 0
    assert after["sla"]["open_within_sla"] == 0