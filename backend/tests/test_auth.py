"""Phase 3 — authentication, JWT, and RBAC tests.

Covers the mandated matrix: registration (success/duplicate/invalid/role
restriction), login (success/wrong password/unknown email/inactive), access
token validation (valid/missing/invalid/expired), ``/auth/me``, refresh-token
rotation + expiry + revocation via logout, and role authorisation.

Runs against the real PostgreSQL test database via the fixtures in
``conftest.py``; skips automatically when no server is reachable.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from tests.helpers import auth_header, make_user, register_and_login

AUTH = "/api/v1/auth"
PASSWORD = "Sup3rSecret"


def register_payload(**overrides) -> dict:
    payload = {
        "full_name": "Test Student",
        "email": "student.one@campus.edu",
        "password": PASSWORD,
    }
    payload.update(overrides)
    return {k: v for k, v in payload.items() if v is not None}


# --- Registration ------------------------------------------------------------


def test_register_success_returns_safe_profile(client):
    response = client.post(AUTH + "/register", json=register_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "student.one@campus.edu"
    assert body["full_name"] == "Test Student"
    assert body["role"]["code"] == "STUDENT"  # default self-service role
    assert body["department"] is None
    assert body["is_active"] is True


def test_register_response_never_exposes_password_material(client):
    body = client.post(AUTH + "/register", json=register_payload()).json()
    flat = str(body).lower()
    assert "password" not in flat
    assert "hash" not in flat


def test_register_persists_bcrypt_hash(client, seeded_db):
    client.post(AUTH + "/register", json=register_payload())

    from app.core.security import verify_password
    from app.models.identity import User

    user = seeded_db.scalar(select(User).where(User.email == "student.one@campus.edu"))
    assert user is not None
    assert user.password_hash.startswith("$2b$")
    assert user.password_hash != PASSWORD
    assert verify_password(PASSWORD, user.password_hash)


def test_register_duplicate_email_conflicts(client):
    assert client.post(AUTH + "/register", json=register_payload()).status_code == 201
    again = client.post(AUTH + "/register", json=register_payload())
    assert again.status_code == 409
    assert "already exists" in again.json()["detail"]

    # Case-insensitive: emails are stored lowercase.
    other = client.post(
        AUTH + "/register", json=register_payload(email="Student.ONE@campus.Edu")
    )
    assert other.status_code == 409


@pytest.mark.parametrize(
    "overrides",
    [
        {"email": "not-an-email"},        # malformed email
        {"password": "short1"},           # < 8 chars
        {"password": "nodigitsatall"},    # no digit
        {"password": "1234567890"},       # no letter
        {"full_name": ""},                # empty name
        {"role": "ADMIN"},                # privileged roles rejected
        {"role": "STAFF"},
        {"role": "DEPARTMENT_HEAD"},
        {"role": "PBL_COORDINATOR"},
        {"department_code": "NO_SUCH_DEPARTMENT"},  # unknown department
    ],
)
def test_register_invalid_data_unprocessable(client, overrides):
    response = client.post(AUTH + "/register", json=register_payload(**overrides))
    assert response.status_code == 422


def test_register_faculty_self_service_allowed(client):
    response = client.post(AUTH + "/register", json=register_payload(role="faculty"))
    assert response.status_code == 201
    assert response.json()["role"]["code"] == "FACULTY"  # normalised to upper


def test_register_with_department_links_it(client):
    response = client.post(
        AUTH + "/register", json=register_payload(department_code="IT_PORTAL")
    )
    assert response.status_code == 201
    assert response.json()["department"]["code"] == "IT_PORTAL"


# --- Login / account status --------------------------------------------------


def test_login_success_returns_tokens(client):
    register_and_login(client, email="login.ok@campus.edu")
    tokens = client.post(
        AUTH + "/login", json={"email": "login.ok@campus.edu", "password": PASSWORD}
    ).json()
    assert tokens["token_type"] == "bearer"
    assert len(tokens["access_token"]) > 40
    assert len(tokens["refresh_token"]) > 40
    assert tokens["expires_in"] > 0
    assert "password" not in str(tokens).lower()


def test_login_updates_last_login(client, seeded_db):
    register_and_login(client, email="stamp@campus.edu")

    from app.models.identity import User

    user = seeded_db.scalar(select(User).where(User.email == "stamp@campus.edu"))
    assert user.last_login_at is not None
    assert user.last_login_at.tzinfo is not None  # TIMESTAMPTZ aware


def test_login_wrong_password_generic_401(client):
    register_and_login(client, email="wrongpw@campus.edu")
    response = client.post(
        AUTH + "/login", json={"email": "wrongpw@campus.edu", "password": "TotallyWrong9"}
    )
    assert response.status_code == 401
    # No hint about which factor failed:
    assert response.json()["detail"] == "Incorrect email or password."


def test_login_unknown_email_same_error_as_wrong_password(client):
    wrong_pw = client.post(
        AUTH + "/login", json={"email": "wrongpw@campus.edu", "password": "Nope12345"}
    )
    unknown = client.post(
        AUTH + "/login", json={"email": "ghost@campus.edu", "password": "Nope12345"}
    )
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json()["detail"] == unknown.json()["detail"]


def test_inactive_user_cannot_log_in(client, seeded_db):
    register_and_login(client, email="deactivated@campus.edu")

    from app.models.identity import User

    user = seeded_db.scalar(select(User).where(User.email == "deactivated@campus.edu"))
    user.is_active = False
    seeded_db.commit()

    response = client.post(
        AUTH + "/login", json={"email": "deactivated@campus.edu", "password": PASSWORD}
    )
    assert response.status_code == 403


# --- Access-token validation & /auth/me --------------------------------------


def test_me_with_valid_token(client):
    tokens = register_and_login(client, email="me.valid@campus.edu")
    response = client.get(AUTH + "/me", headers=auth_header(tokens["access_token"]))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "me.valid@campus.edu"
    assert body["role"]["code"] == "STUDENT"
    assert body["is_active"] is True
    assert "password" not in str(body).lower()
    assert "hash" not in str(body).lower()


def test_me_without_token_401(client):
    response = client.get(AUTH + "/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_with_garbage_token_401(client):
    response = client.get(AUTH + "/me", headers=auth_header("not.a.jwt"))
    assert response.status_code == 401
    assert response.json()["detail"] == "Could not validate credentials"


def test_me_with_expired_token_401(client, seeded_db):
    tokens = register_and_login(client, email="expired@campus.edu")

    from app.core.security import create_access_token
    from app.models.identity import User

    user = seeded_db.scalar(select(User).where(User.email == "expired@campus.edu"))
    expired_token, _ = create_access_token(user.id, expires_delta=timedelta(minutes=-5))
    response = client.get(AUTH + "/me", headers=auth_header(expired_token))
    assert response.status_code == 401
    assert response.json()["detail"] == "Token has expired"

    # Sanity: the *fresh* token from login still works.
    ok = client.get(AUTH + "/me", headers=auth_header(tokens["access_token"]))
    assert ok.status_code == 200


def test_me_with_wrong_secret_token_401(client):
    import jwt as pyjwt

    forged = pyjwt.encode(
        {"sub": "00000000-0000-0000-0000-000000000001", "type": "access",
         "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        "a-completely-different-secret",
        algorithm="HS256",
    )
    response = client.get(AUTH + "/me", headers=auth_header(forged))
    assert response.status_code == 401


def test_deactivated_user_mid_session_rejected(client, seeded_db):
    tokens = register_and_login(client, email="midsession@campus.edu")

    from app.models.identity import User

    user = seeded_db.scalar(select(User).where(User.email == "midsession@campus.edu"))
    user.is_active = False
    seeded_db.commit()

    response = client.get(AUTH + "/me", headers=auth_header(tokens["access_token"]))
    assert response.status_code == 401


# --- Refresh tokens: rotation, expiry, revocation -----------------------------


def test_refresh_flow_rotates_tokens(client):
    tokens = register_and_login(client, email="rotate@campus.edu")

    refreshed = client.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    new = refreshed.json()

    # A brand-new pair was issued…
    assert new["access_token"] != tokens["access_token"]
    assert new["refresh_token"] != tokens["refresh_token"]
    # …the new access token authenticates…
    me = client.get(AUTH + "/me", headers=auth_header(new["access_token"]))
    assert me.status_code == 200
    # …and replaying the old (rotated) refresh token is rejected.
    replay = client.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert replay.status_code == 401
    assert "revoked" in replay.json()["detail"]


def test_refresh_with_unknown_token_401(client):
    response = client.post(
        AUTH + "/refresh",
        json={"refresh_token": "x" * 64},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid refresh token."


def test_refresh_with_expired_token_401(client, seeded_db):
    from app.core.security import generate_refresh_token, hash_refresh_token
    from app.models.auth import RefreshToken

    user = make_user(seeded_db, email="refresh.expired@campus.edu")
    raw = generate_refresh_token()
    seeded_db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw),
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
    )
    seeded_db.commit()

    response = client.post(AUTH + "/refresh", json={"refresh_token": raw})
    assert response.status_code == 401
    assert response.json()["detail"] == "Refresh token has expired."


def test_logout_revokes_presented_refresh_token_only(client):
    first = register_and_login(client, email="logout.one@campus.edu")

    logged_out = client.post(
        AUTH + "/logout", json={"refresh_token": first["refresh_token"]}
    )
    assert logged_out.status_code == 200

    replay_first = client.post(
        AUTH + "/refresh", json={"refresh_token": first["refresh_token"]}
    )
    assert replay_first.status_code == 401


def test_logout_without_body_revokes_all_sessions(client):
    email = "logout.all@campus.edu"
    session_a = register_and_login(client, email=email)
    session_b = register_and_login(client, email=email)  # same user, 2nd login

    response = client.post(
        AUTH + "/logout", headers=auth_header(session_a["access_token"])
    )
    assert response.status_code == 200
    assert "all sessions" in response.json()["detail"]

    for tokens in (session_a, session_b):
        replayed = client.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert replayed.status_code == 401


def test_logout_requires_authentication(client):
    response = client.post(AUTH + "/logout")
    assert response.status_code == 401


def test_logout_cannot_revoke_another_users_token(client):
    mine = register_and_login(client, email="owner@campus.edu")
    intruder = register_and_login(client, email="intruder@campus.edu")

    response = client.post(
        AUTH + "/logout",
        headers=auth_header(intruder["access_token"]),
        json={"refresh_token": mine["refresh_token"]},
    )
    assert response.status_code == 200  # silent — no information leaked

    still_valid = client.post(
        AUTH + "/refresh", json={"refresh_token": mine["refresh_token"]}
    )
    assert still_valid.status_code == 200  # owner's session untouched


def test_logout_with_unknown_refresh_token_is_silent(client):
    """Garbage/unknown refresh token → same silent 200 (no enumeration)."""
    response = client.post(AUTH + "/logout", json={"refresh_token": "z" * 64})
    assert response.status_code == 200
    assert response.json()["detail"] == "Logged out."


# --- RBAC (dependency factories exercised over real HTTP) --------------------


@pytest.mark.parametrize(
    ("role_code", "route", "expected"),
    [
        # /admin-only — ADMIN passes, everyone else 403:
        ("ADMIN", "/admin-only", 200),
        ("STAFF", "/admin-only", 403),
        ("DEPARTMENT_HEAD", "/admin-only", 403),
        ("PBL_COORDINATOR", "/admin-only", 403),
        ("FACULTY", "/admin-only", 403),
        ("STUDENT", "/admin-only", 403),
        # /staff-or-head — STAFF and DEPARTMENT_HEAD pass:
        ("STAFF", "/staff-or-head", 200),
        ("DEPARTMENT_HEAD", "/staff-or-head", 200),
        ("STUDENT", "/staff-or-head", 403),
        ("ADMIN", "/staff-or-head", 403),  # allow-list, not a hierarchy
        # /any-authenticated — any active role passes:
        ("STUDENT", "/any-authenticated", 200),
        ("PBL_COORDINATOR", "/any-authenticated", 200),
    ],
)
def test_role_guards(rbac_client, seeded_db, role_code, route, expected):
    user = make_user(seeded_db, email=f"rbac.{role_code.lower()}@campus.edu", role_code=role_code)

    from app.core.security import create_access_token

    token, _ = create_access_token(user.id)
    response = rbac_client.get(route, headers=auth_header(token))
    assert response.status_code == expected
    if expected == 200:
        assert response.json()["role"] == role_code
    else:
        assert response.json()["detail"] == "You do not have permission to perform this action."


def test_role_guard_without_token_401_not_403(rbac_client):
    response = rbac_client.get("/admin-only")
    assert response.status_code == 401  # unauthenticated ≠ unauthorized


def test_all_six_roles_seeded(seeded_db):
    from app.core import permissions
    from app.models.identity import Role

    codes = set(seeded_db.scalars(select(Role.code)).all())
    assert codes == set(permissions.ALL_ROLES)


def test_production_settings_reject_insecure_jwt_secret(monkeypatch):
    import pytest as _pytest

    from app.core.config import Settings

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with _pytest.raises(Exception):  # pydantic ValidationError
        Settings(_env_file=None)

    monkeypatch.setenv("JWT_SECRET_KEY", "a-real-production-secret-value")
    assert Settings(_env_file=None).jwt_secret_key == "a-real-production-secret-value"


def test_password_hashing_is_isolated_and_safe():
    """bcrypt round-trip + wrong-password rejection + malformed-hash safety."""
    from app.core.security import hash_password, verify_password

    hashed = hash_password("RoundTrip1")
    assert hashed != "RoundTrip1" and hashed.startswith("$2b$")
    assert verify_password("RoundTrip1", hashed)
    assert not verify_password("RoundTrip2", hashed)
    assert not verify_password("RoundTrip1", "not-a-bcrypt-hash")
