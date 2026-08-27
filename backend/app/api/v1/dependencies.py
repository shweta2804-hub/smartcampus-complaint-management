"""Reusable authentication / authorisation dependencies (Phase 3).

Every protected route in every future phase composes these — never ad-hoc
role checks inside handlers (ARCHITECTURE.md §security):

- ``get_current_user``      — resolve + validate the Bearer JWT → ORM ``User``
- ``require_authenticated_user`` — explicit alias for readability
- ``require_roles(*codes)`` — factory: allow-list of role codes, else 403
- ``require_admin``         — shorthand for ADMIN-only routes

Errors are deliberately generic (401/403) so nothing about token internals or
account existence leaks to clients.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.security import ExpiredTokenError, InvalidTokenError, decode_access_token
from app.db.session import get_db
from app.models.identity import User

# Presented in OpenAPI as a named "bearerAuth" scheme → Swagger's Authorize
# button. auto_error=False lets us emit our own uniform 401 below.
http_bearer = HTTPBearer(
    auto_error=False,
    description="Paste the access token returned by POST /api/v1/auth/login.",
)

_UNAUTHENTICATED = {"WWW-Authenticate": "Bearer"}


def _not_authenticated(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=_UNAUTHENTICATED
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(http_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Validate the access token and load its (active) user from the database."""
    if credentials is None or not credentials.credentials:
        raise _not_authenticated("Not authenticated")

    try:
        subject = decode_access_token(credentials.credentials)
    except ExpiredTokenError as exc:
        raise _not_authenticated("Token has expired") from exc
    except InvalidTokenError as exc:
        raise _not_authenticated("Could not validate credentials") from exc

    user = db.get(User, uuid.UUID(subject))
    if user is None:
        # Account deleted after issuing the token.
        raise _not_authenticated("Could not validate credentials")
    if not user.is_active:
        # Deactivated mid-session: refuse to authenticate them anywhere.
        raise _not_authenticated("User account is inactive")

    return user


require_authenticated_user: Callable[..., User] = get_current_user
"""Alias used by routes that only need 'any active user' semantics."""


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(http_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """Non-raising variant of :func:`get_current_user` → ``User | None``.

    Returns the authenticated, active user, or ``None`` when the request carries
    no, expired, or otherwise invalid credentials — the reason is never exposed.
    Used by endpoints that can act with either an access token *or* another
    credential (``/auth/logout`` accepts the presented refresh token as the
    credential when no access token is supplied).
    """
    if credentials is None or not credentials.credentials:
        return None
    try:
        subject = decode_access_token(credentials.credentials)
    except (ExpiredTokenError, InvalidTokenError):
        return None
    user = db.get(User, uuid.UUID(subject))
    if user is None or not user.is_active:
        return None
    return user


def require_roles(*allowed_role_codes: str) -> Callable[..., User]:
    """Dependency factory guarding a route to the given role codes.

    Usage::

        @router.post("/admin/reset", dependencies=[Depends(require_roles(ADMIN))])
        def reset(...): ...

        current: User = Depends(require_roles(STAFF, DEPARTMENT_HEAD))
    """

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.code not in allowed_role_codes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return _dependency


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """ADMIN-only guard (shorthand used across admin CRUD modules)."""
    if current_user.role.code != permissions.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )
    return current_user


__all__ = [
    "get_current_user",
    "get_optional_current_user",
    "require_authenticated_user",
    "require_roles",
    "require_admin",
]
