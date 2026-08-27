"""Pydantic request/response schemas (API contracts).

Introduced in Phase 3 for the auth endpoints; later phases add their own
modules here (complaint.py, user.py, ...). Schemas are the only place request
bodies are validated — endpoints never accept raw dicts.
"""

from app.schemas.auth import (
    DepartmentOut,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RoleOut,
    TokenResponse,
    UserOut,
)

__all__ = [
    "DepartmentOut",
    "LoginRequest",
    "LogoutRequest",
    "MessageResponse",
    "RefreshRequest",
    "RegisterRequest",
    "RoleOut",
    "TokenResponse",
    "UserOut",
]
