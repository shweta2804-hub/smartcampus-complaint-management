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
from app.schemas.categories import CategoryCreate, CategoryOut, CategoryUpdate
from app.schemas.complaints import (
    AttachmentMeta,
    AttachmentOut,
    CommentCreate,
    CommentOut,
    ComplaintCreate,
    ComplaintListResponse,
    ComplaintOut,
    ComplaintUpdate,
    ResolveRequest,
    StatusHistoryOut,
    StatusUpdateRequest,
)
from app.schemas.departments import (
    DepartmentCreate,
    DepartmentOut as _DeptOut,  # richer department payload (Phase 4)
    DepartmentUpdate,
)
from app.schemas.users import UserCreate, UserUpdate, to_user_out

__all__ = [
    "AttachmentMeta",
    "AttachmentOut",
    "CategoryCreate",
    "CategoryOut",
    "CategoryUpdate",
    "CommentCreate",
    "CommentOut",
    "ComplaintCreate",
    "ComplaintListResponse",
    "ComplaintOut",
    "ComplaintUpdate",
    "DepartmentCreate",
    "DepartmentOut",
    "DepartmentUpdate",
    "LoginRequest",
    "LogoutRequest",
    "MessageResponse",
    "RefreshRequest",
    "RegisterRequest",
    "ResolveRequest",
    "RoleOut",
    "StatusHistoryOut",
    "StatusUpdateRequest",
    "TokenResponse",
    "UserCreate",
    "UserOut",
    "UserUpdate",
    "to_user_out",
]
