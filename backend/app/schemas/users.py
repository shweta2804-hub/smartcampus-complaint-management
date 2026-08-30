"""User-management schemas (Phase 4).

Reuses the safe ``UserOut``/``RoleOut``/``DepartmentOut`` shapes from
:mod:`app.schemas.auth` — there is exactly one user serialiser in the project
(``to_user_out``) and it can never emit password material. Admin operations
(address, role, department, activation) and self-service profile edits are
separate request schemas so the API surface documents what each caller may
change; the router additionally enforces it (client input is never trusted).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import PasswordPolicyError, validate_password_strength
from app.schemas.auth import DepartmentOut, RoleOut, UserOut

if TYPE_CHECKING:  # pragma: no cover — type-only import of the ORM class
    from app.models.identity import User


class UserCreate(BaseModel):
    """POST /users — ADMIN creates an account with any role (the controlled
    path for privileged roles; self-registration stays STUDENT/FACULTY only)."""

    email: EmailStr
    password: str = Field(repr=False)  # excluded from repr → never in logs
    full_name: str = Field(min_length=2, max_length=150)
    role_code: str = Field(min_length=2, max_length=32)
    department_code: str | None = Field(default=None, max_length=40)
    roll_no: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("full_name", "roll_no", "phone", "department_code", "role_code")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("role_code")
    @classmethod
    def _upper_role(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @field_validator("password")
    @classmethod
    def _password_policy(cls, value: str) -> str:
        try:
            return validate_password_strength(value)
        except PasswordPolicyError as exc:
            raise ValueError(str(exc)) from exc


class UserUpdate(BaseModel):
    """PATCH /users/{id} — partial update.

    ``full_name``/``phone`` are self-service fields every authenticated user may
    change on their own record. ``role_code``/``department_code``/``is_active``
    are ADMIN-only; the router rejects non-admins who touch them (detected via
    ``model_fields_set``, so absent ≠ cleared). ``email`` is intentionally
    immutable in Phase 4 — it is the login identity and unique key.
    """

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=20)
    role_code: str | None = Field(default=None, min_length=2, max_length=32)
    department_code: str | None = Field(default=None, max_length=40)
    is_active: bool | None = None

    @field_validator("full_name", "phone", "department_code", "role_code")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("role_code")
    @classmethod
    def _upper_role(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @property
    def privileged_fields_set(self) -> set[str]:
        """Fields in the payload that only an ADMIN may change."""
        return {"role_code", "department_code", "is_active"} & self.model_fields_set


def to_user_out(user: "User") -> UserOut:
    """The single user serialiser (Phase 3 ``auth._user_out``, promoted in
    Phase 4 so every module shares it).

    Explicitly constructed from ORM attributes while the session is open —
    deliberately NOT ``from_attributes`` on the ORM class, so a future field
    addition can never silently leak ``password_hash`` or token material.
    """
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        roll_no=user.roll_no,
        phone=user.phone,
        role=RoleOut(code=user.role.code, name=user.role.name),
        department=(
            DepartmentOut(
                id=user.department.id, name=user.department.name, code=user.department.code
            )
            if user.department is not None
            else None
        ),
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )