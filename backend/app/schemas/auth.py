"""Authentication schemas (Phase 3).

Request validation + *safe* response shapes. ``UserOut`` is the single serialiser
for user data across auth endpoints — it is constructed explicitly from ORM
objects and has no field that could ever carry ``password_hash``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core import permissions
from app.core.security import PasswordPolicyError, validate_password_strength


class RegisterRequest(BaseModel):
    """POST /auth/register — public self-service sign-up."""

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(repr=False)  # excluded from repr → never in logs
    role: str | None = Field(
        default=None,
        description=f"Optional requested role. Allowed: {sorted(permissions.SELF_REGISTRATION_ROLES)}",
    )
    department_code: str | None = Field(default=None, max_length=40)
    roll_no: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=20)

    @field_validator("full_name", "roll_no", "phone", "department_code")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("password")
    @classmethod
    def _password_policy(cls, value: str) -> str:
        try:
            return validate_password_strength(value)
        except PasswordPolicyError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("role")
    @classmethod
    def _self_service_roles_only(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        if value not in permissions.SELF_REGISTRATION_ROLES:
            raise ValueError(
                "Role not permitted for self-registration. "
                f"Allowed: {sorted(permissions.SELF_REGISTRATION_ROLES)}. "
                "Privileged roles are granted by an administrator."
            )
        return value


class LoginRequest(BaseModel):
    """POST /auth/login."""

    email: EmailStr
    password: str = Field(repr=False)


class RefreshRequest(BaseModel):
    """POST /auth/refresh."""

    refresh_token: str = Field(min_length=32, max_length=256, repr=False)


class LogoutRequest(BaseModel):
    """POST /auth/logout — omit ``refresh_token`` to revoke every session."""

    refresh_token: str | None = Field(default=None, min_length=32, max_length=256, repr=False)


class RoleOut(BaseModel):
    code: str
    name: str


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str


class UserOut(BaseModel):
    """Safe user representation — no ``password_hash``, no security internals."""

    id: uuid.UUID
    email: EmailStr
    full_name: str
    roll_no: str | None
    phone: str | None
    role: RoleOut
    department: DepartmentOut | None
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class TokenResponse(BaseModel):
    """Login / refresh response. ``expires_in`` is access-token seconds."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class MessageResponse(BaseModel):
    detail: str
