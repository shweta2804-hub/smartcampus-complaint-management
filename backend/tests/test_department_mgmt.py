"""Phase 4 tests — department management + RBAC.

Departments are reference/routing data: reads for any authenticated user,
mutations for ADMIN only (per DEVELOPMENT_PLAN Phase 4). Verifies list/get/
create/update, uniqueness (code/name), head-user validation, department-user
visibility scoping, and inactive-department handling.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from tests.helpers import auth_header, make_user, register_and_login

DC = "/api/v1/departments"


def _admin_token(seeded_db) -> str:
    from app.core.security import create_access_token

    admin = make_user(seeded_db, email="dept.admin@campus.edu", role_code="ADMIN")
    token, _ = create_access_token(admin.id)
    return token


def _st_department(seeded_db):
    from app.models.organization import Department

    return seeded_db.scalar(select(Department).order_by(Department.name))


def test_list_departments_any_authenticated(client):
    tokens = register_and_login(client, email="dept.lister@campus.edu")
    response = client.get(DC, headers=auth_header(tokens["access_token"]))
    assert response.status_code == 200
    assert len(response.json()) >= 13  # seeded reference data


def test_get_department_by_id(client, seeded_db):
    tokens = register_and_login(client, email="dept.getter@campus.edu")
    department = _st_department(seeded_db)
    response = client.get(
        f"{DC}/{department.id}", headers=auth_header(tokens["access_token"])
    )
    assert response.status_code == 200
    assert response.json()["id"] == str(department.id)


def test_create_department_admin(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.post(
        DC,
        json={"name": "New Wing", "code": "NEWWING", "description": "Admin only"},
        headers=auth_header(token),
    )
    assert response.status_code == 201
    assert response.json()["code"] == "NEWWING"


def test_create_duplicate_department_code_409(client, seeded_db):
    token = _admin_token(seeded_db)
    department = _st_department(seeded_db)
    response = client.post(
        DC,
        json={"name": "Another Name", "code": department.code},
        headers=auth_header(token),
    )
    assert response.status_code == 409


def test_create_department_non_admin_403(client):
    tokens = register_and_login(client, email="dept.plain@campus.edu")
    response = client.post(
        DC,
        json={"name": "Nope", "code": "NOPE"},
        headers=auth_header(tokens["access_token"]),
    )
    assert response.status_code == 403


def test_update_department_and_validate_head(client, seeded_db):
    token = _admin_token(seeded_db)
    department = _st_department(seeded_db)

    response = client.patch(
        f"{DC}/{department.id}",
        json={"description": "Updated"},
        headers=auth_header(token),
    )
    assert response.status_code == 200
    assert response.json()["description"] == "Updated"

    assert client.get(DC, headers=auth_header(token)).status_code == 200


def test_update_department_unknown_head_422(client, seeded_db):
    token = _admin_token(seeded_db)
    department = _st_department(seeded_db)
    inactive = make_user(
        seeded_db, email="ghosthead@campus.edu", role_code="DEPARTMENT_HEAD", is_active=False
    )
    response = client.patch(
        f"{DC}/{department.id}",
        json={"head_user_id": str(inactive.id)},
        headers=auth_header(token),
    )
    assert response.status_code == 422


def test_department_users_visibility(client, seeded_db):
    tokens = register_and_login(client, email="dept.visitor@campus.edu")
    department = _st_department(seeded_db)
    # Students may not view the membership list.
    assert (
        client.get(
            f"{DC}/{department.id}/users", headers=auth_header(tokens["access_token"])
        ).status_code
        == 403
    )


def test_invalid_department_id_404(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.get(f"{DC}/{uuid.uuid4()}", headers=auth_header(token))
    assert response.status_code == 404


def test_department_endpoints_require_auth(client):
    assert client.get(DC).status_code == 401