"""Phase 4 tests — complaint-category management + RBAC.

Categories are reference data tied to a default department (NOT NULL + RESTRICT
in the Phase 2 schema). Reads for any authenticated user, mutations ADMIN-only.
Verifies list/get/create/update, unique codes, department filtering, and
invalid-department references.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from tests.helpers import auth_header, make_user, register_and_login

CC = "/api/v1/categories"


def _admin_token(seeded_db) -> str:
    from app.core.security import create_access_token

    admin = make_user(seeded_db, email="cat.admin@campus.edu", role_code="ADMIN")
    token, _ = create_access_token(admin.id)
    return token


def _st_and_cat(seeded_db):
    from app.models.organization import ComplaintCategory, Department

    department = seeded_db.scalar(select(Department).where(Department.code == "IT_PORTAL"))
    category = seeded_db.scalar(
        select(ComplaintCategory).where(ComplaintCategory.code == "IT_PORTAL")
    )
    return department, category


def test_list_categories_any_authenticated(client):
    tokens = register_and_login(client, email="cat.lister@campus.edu")
    response = client.get(CC, headers=auth_header(tokens["access_token"]))
    assert response.status_code == 200
    assert len(response.json()) >= 13


def test_filter_categories_by_department(client, seeded_db):
    tokens = register_and_login(client, email="cat.cur@campus.edu")
    department, _ = _st_and_cat(seeded_db)
    response = client.get(
        f"{CC}?department_id={department.id}", headers=auth_header(tokens["access_token"])
    )
    assert response.status_code == 200
    assert all(c["default_department"]["id"] == str(department.id) for c in response.json())

    by_code = client.get(
        f"{CC}?department_code={department.code}", headers=auth_header(tokens["access_token"])
    )
    assert by_code.status_code == 200
    assert len(by_code.json()) == len(response.json())


def test_get_category_by_id(client, seeded_db):
    tokens = register_and_login(client, email="cat.getter@campus.edu")
    _, category = _st_and_cat(seeded_db)
    response = client.get(f"{CC}/{category.id}", headers=auth_header(tokens["access_token"]))
    assert response.status_code == 200
    assert response.json()["id"] == str(category.id)


def test_create_category_admin(client, seeded_db):
    token = _admin_token(seeded_db)
    department, _ = _st_and_cat(seeded_db)
    response = client.post(
        CC,
        json={"code": "AUDIT", "name": "Audit", "default_department_id": str(department.id)},
        headers=auth_header(token),
    )
    assert response.status_code == 201
    assert response.json()["code"] == "AUDIT"


def test_create_category_duplicate_code_409(client, seeded_db):
    token = _admin_token(seeded_db)
    department, _ = _st_and_cat(seeded_db)
    response = client.post(
        CC,
        json={
            "code": "IT_PORTAL",
            "name": "Duplicate",
            "default_department_id": str(department.id),
        },
        headers=auth_header(token),
    )
    assert response.status_code == 409


def test_create_category_non_admin_403(client):
    tokens = register_and_login(client, email="cat.plain@campus.edu")
    response = client.post(
        CC,
        json={"code": "X", "name": "X", "default_department_id": str(uuid.uuid4())},
        headers=auth_header(tokens["access_token"]),
    )
    assert response.status_code == 403


def test_create_category_invalid_department_422(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.post(
        CC,
        json={
            "name": "Orphan",
            "code": "ORPHAN",
            "default_department_id": str(uuid.uuid4()),
        },
        headers=auth_header(token),
    )
    assert response.status_code == 422


def test_update_category_reassign_and_deactivate(client, seeded_db):
    from app.models.organization import Department

    token = _admin_token(seeded_db)
    _, category = _st_and_cat(seeded_db)
    lib_department = seeded_db.scalar(
        select(Department).where(Department.code == "LIBRARY")
    )
    response = client.patch(
        f"{CC}/{category.id}",
        json={"name": "Support", "default_department_id": str(lib_department.id)},
        headers=auth_header(token),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Support"
    assert body["default_department"]["code"] == "LIBRARY"

    deactivated = client.patch(
        f"{CC}/{category.id}", json={"is_active": False}, headers=auth_header(token)
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False


def test_invalid_category_id_404(client, seeded_db):
    token = _admin_token(seeded_db)
    response = client.get(f"{CC}/{uuid.uuid4()}", headers=auth_header(token))
    assert response.status_code == 404


def test_category_endpoints_require_auth(client):
    assert client.get(CC).status_code == 401