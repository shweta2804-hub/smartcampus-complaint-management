"""Regression tests — PostgreSQL INET ip_address serialization (audit trail).

``audit_logs.ip_address`` is a PostgreSQL ``INET`` column. On write the audit
writer already stores a normalized string, but on **read** psycopg hands the
value back as an ``ipaddress.IPv4Address``/``IPv6Address`` object, and the
``AuditLogOut.ip_address: str | None`` contract rejected it with a pydantic
``string_type`` error — i.e. ``GET /api/v1/audit`` 500'd for every role in any
environment with a real client IP (the unit suite always sees ``ip IS NULL``
because TestClient's ``request.client.host`` is ``"testclient"``, which the
writer normalizes to NULL).

These tests reproduce the production shape inside the standard test
architecture: a valid INET literal is written with raw SQL, the ORM cache is
expired so the endpoint's SELECT re-reads the column through psycopg, and the
HTTP response must come back 200 with ``ip_address`` as a plain string.
"""

from __future__ import annotations

from sqlalchemy import text

from tests.helpers import auth_header
from tests.test_complaint_mgmt import create_complaint, make_fast_user, user_token

AUDIT = "/api/v1/audit"


def _stamp_real_ip(session, ip: str) -> None:
    """Give every audit row a real INET value, as production requests do."""
    session.execute(text("UPDATE audit_logs SET ip_address = :ip"), {"ip": ip})
    # The endpoint re-queries through the same session; drop cached attribute
    # state so the SELECT re-fetches the column (psycopg -> IPv4Address).
    session.expire_all()


def test_audit_ip_address_round_trips_as_string(client, seeded_db):
    """The regression: a non-NULL INET value must not 500 and must be a str."""
    user = make_fast_user(seeded_db, email="audit.ip.v4@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    _stamp_real_ip(seeded_db, "203.0.113.9")
    response = client.get(AUDIT, headers=auth_header(token))

    assert response.status_code == 200, response.text
    mine = [r for r in response.json()["items"] if r["entity_id"] == body["id"]]
    assert mine, "the reporter must see the audit row for their own complaint"
    assert mine[0]["ip_address"] == "203.0.113.9"
    assert isinstance(mine[0]["ip_address"], str)


def test_audit_ipv6_address_round_trips_as_string(client, seeded_db):
    """INET also covers IPv6; the coercion must not mangle it."""
    user = make_fast_user(seeded_db, email="audit.ip.v6@campus.edu")
    token = user_token(seeded_db, user)
    body = create_complaint(client, token, seeded_db)

    _stamp_real_ip(seeded_db, "2001:db8::1")
    response = client.get(AUDIT, headers=auth_header(token))

    assert response.status_code == 200, response.text
    mine = [r for r in response.json()["items"] if r["entity_id"] == body["id"]]
    assert mine, "the reporter must see the audit row for their own complaint"
    assert mine[0]["ip_address"] == "2001:db8::1"
    assert isinstance(mine[0]["ip_address"], str)


def test_audit_admin_sees_stamped_ip_for_other_reporters_rows(client, seeded_db):
    """ADMIN reads rows it did not author and still gets string ip_address."""
    admin = make_fast_user(seeded_db, email="audit.ip.admin@campus.edu", role_code="ADMIN")
    admin_token = auth_header(user_token(seeded_db, admin))
    user = make_fast_user(seeded_db, email="audit.ip.reporter@campus.edu")
    body = create_complaint(client, user_token(seeded_db, user), seeded_db)

    _stamp_real_ip(seeded_db, "192.0.2.44")
    rows = client.get(AUDIT, headers=admin_token).json()["items"]
    mine = [r for r in rows if r["entity_id"] == body["id"]]
    assert mine and mine[0]["ip_address"] == "192.0.2.44"
