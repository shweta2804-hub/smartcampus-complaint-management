"""Phase 4 tests — user management + role/RBAC behaviour.

Assumes the seeded test database (roles/departments/categories) from the
``client`` fixture. Covers the controlled admin path (``POST /api/v1/users``),
self-service profile edits, the privilege-escalation guard, department-head
scoping, and the guarantee that password/token material is never serialised.
"""

from __future__ import annotations

import uuid

from tests.helpers import auth_header, make_user, register_and_login

UC = "/api/v1/users"


def _admin_token(seeded_db) -> str:
    from app.core.security import create_access_token

    admin = make_user(seeded_db, email="audit.admin@campus.edu", role_code="ADMIN")
    token, _ = create_access_token(admin.id)
    return token


def _dept_head_token(seeded_db) -> str:
    from app.core.security import create_access_token

    head = make_user(
        seeded_db,
        email="dept.head@campus.edu",
        role_code="DEPARTMENT_HEAD",
        department_code="IT_PORTAL",
    )
    token, _ = create_access_token(head.id)
    return token


def test_student_can_read_own_profile(client, seeded_db):
    tokens = register_and_login(client, email="self.redex@campus.edu")
    me = client.get("/api/v1/auth/me", headers=auth_header(tokens["access_token"])).json()
    response = client.get(f"{UC}/{me['id']}", headers=auth_header(tokens["access_token"]))
    assert response.status_code == 200
    assert response.json()["email"] == "self.redex@campus.edu"


def test_student_cannot_list_users(client):
    tokens = register_and_login(client, email="nolic@campus.edu")
    response = client.get(UC, headers=auth_header(tokens["access_token"]))
    assert response.status_code == 403


def test_student_cannot_read_another_user(client, seeded_db):
    victim = make_user(seeded_db, email="victim@campus.edu")
    tokens = register_and_login(client, email="attacker@campus.edu")
    response = client.get(f"{UC}/{victim.id}", headers=auth_header(tokens["access_token"]))
    assert response.status_code == 403


def test_student_can_update_own_full_name_and_phone(client):
    tokens = register_and_login(client, email="self.ever@campus.edu")
    token = tokens["access_token"]
    me = client.get("/api/v1/auth/me", headers=auth_header(token)).json()

    response = client.patch(
        f"{UC}/{me['id']}",
        json={"full_name": "New Name", "phone": "+919999999999"},
        headers=auth_header(token),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["full_name"] == "New Name"
    assert body["phone"] == "+919999999999"


def test_student_cannot_self_promote(client):
    tokens = register_and_login(client, email="wannabe@campus.edu")
    me = client.get(
        "/api/v1/auth/me", headers=auth_header(tokens["access_token"])
    ).json()

    response = client.patch(
        f"{UC}/{me['id']}",
        json={"role_code": "ADMIN"},
        headers=auth_header(tokens["access_token"]),
    )
    assert response.status_code == 403


def test_admin_can_list_users_and_excludes_sensitive_fields(client, seeded_db):
    token = _admin_token(seeded_db)
    make_user(seeded_db, email="filter.one@campus.edu")
    response = client.get(UC, headers=auth_header(token))
    assert response.status_code == 200
    body = response.json()
    assert any(u["email"] == "audit.admin@campus.edu" for u in body)
    assert any(u["email"] == "filter.one@campus.edu" for u in body)
    assert all("password_hash" not in str(u).lower() for u in body)
    assert all("$2b$" not in str(u) for u in body)


def test_admin_can_create_user_any_role(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.post(
        UC,
        json={
            "email": "mint.staff@campus.edu",
            "password": "Passw0rd123",
            "full_name": "Minted Staff",
            "role_code": "STAFF",
            "department_code": "IT_PORTAL",
        },
        headers=auth_header(token),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["role"]["code"] == "STAFF"
    assert body["department"]["code"] == "IT_PORTAL"
    assert "password" not in str(body).lower() and "hash" not in str(body).lower()


def test_admin_create_duplicate_email_409(client, seeded_db):
    token = _admin_token(seeded_db)
    make_user(seeded_db, email="dupmint@campus.edu")
    response = client.post(
        UC,
        json={
            "email": "dupmint@campus.edu",
            "password": "Passw0rd123",
            "full_name": "Dup",
            "role_code": "STUDENT",
        },
        headers=auth_header(token),
    )
    assert response.status_code == 409


def test_admin_create_unknown_role_422(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.post(
        UC,
        json={
            "email": "badrole@campus.edu",
            "password": "Passw0rd123",
            "full_name": "X",
            "role_code": "NONEXISTENT",
        },
        headers=auth_header(token),
    )
    assert response.status_code == 422


def test_admin_create_invalid_dept_422(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.post(
        UC,
        json={
            "email": "baddept@campus.edu",
            "password": "Passw0rd123",
            "full_name": "X",
            "role_code": "STUDENT",
            "department_code": "NO_SUCH_DEPT",
        },
        headers=auth_header(token),
    )
    assert response.status_code == 422


def test_admin_can_change_role_and_deactivate(client, seeded_db):
    token = _admin_token(seeded_db)
    staff = make_user(seeded_db, email="reole@campus.edu", role_code="STAFF")
    response = client.patch(
        f"{UC}/{staff.id}",
        json={"role_code": "FACULTY", "is_active": False},
        headers=auth_header(token),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"]["code"] == "FACULTY"
    assert body["is_active"] is False

    login = client.post(
        "/api/v1/auth/login", json={"email": "reole@campus.edu", "password": "Passw0rd!"}
    )
    assert login.status_code == 403


def test_department_head_lists_own_dept_only(client, seeded_db):
    token = _dept_head_token(seeded_db)
    head = make_user(
        seeded_db, email="chief@campus.edu", role_code="DEPARTMENT_HEAD", department_code="IT_PORTAL"
    )
    in_dept = make_user(seeded_db, email="mate@campus.edu", role_code="STAFF", department_code="IT_PORTAL")
    other = make_user(seeded_db, email="elsewhere@campus.edu", role_code="STAFF", department_code="LIBRARY")

    response = client.get(UC, headers=auth_header(token))
    assert response.status_code == 200
    emails = {u["email"] for u in response.json()}
    assert head.email in emails and in_dept.email in emails
    assert other.email not in emails

    other_read = client.get(f"{UC}/{other.id}", headers=auth_header(token))
    assert other_read.status_code == 403


def test_roles_list_returns_all_six(client):
    tokens = register_and_login(client, email="rols.look@campus.edu")
    response = client.get("/api/v1/roles", headers=auth_header(tokens["access_token"]))
    assert response.status_code == 200
    codes = {r["code"] for r in response.json()}
    assert codes == {
        "STUDENT",
        "FACULTY",
        "STAFF",
        "DEPARTMENT_HEAD",
        "PBL_COORDINATOR",
        "ADMIN",
    }


def test_invalid_user_id_404(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.get(f"{UC}/{uuid.uuid4()}", headers=auth_header(token))
    assert response.status_code == 404


def test_user_endpoints_require_auth(client):
    assert client.get(UC).status_code == 401
    assert client.get("/api/v1/roles").status_code == 401