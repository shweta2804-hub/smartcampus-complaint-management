"""Authentication endpoints (Phase 3): /auth/register|login|refresh|logout|me.

Design notes
------------
- Login failures are **generic** ("Incorrect email or password") whether the
  email is unknown or the password is wrong — no account enumeration.
- Inactive accounts are only revealed *after* correct credentials (403), so a
  deactivated state cannot be probed by unauthenticated attackers either.
- Access tokens are stateless and short-lived; refresh tokens are opaque,
  DB-persisted as SHA-256 digests and **rotated on every refresh** — a replayed
  (already-revoked) token is therefore rejected immediately.
- Logout has two forms: with a ``refresh_token`` body the presented token is
  itself the credential (no access token required) and that one session is
  revoked; with no body a valid access token is required and **all** of the
  user's sessions are revoked. Foreign/unknown/already-revoked tokens always
  get the same silent ``200`` — nothing about validity or ownership leaks.
- Outstanding access tokens simply expire within ACCESS_TOKEN_EXPIRE_MINUTES.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user, get_optional_current_user
from app.core import permissions
from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.db.session import get_db
from app.models.auth import RefreshToken
from app.models.identity import Role, User
from app.models.organization import Department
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

router = APIRouter(prefix="/auth", tags=["auth"])


# --- helpers ---------------------------------------------------------------


def _user_out(user: User) -> UserOut:
    """Explicit serialiser — touches relationships while the session is open.

    Deliberately NOT ``from_attributes`` on the ORM class: that would make it
    far too easy for a future field addition to leak ``password_hash``.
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


def _issue_refresh_token(db: Session, user_id) -> str:
    """Persist a hashed refresh token; return the raw value (client sees once)."""
    raw = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=hash_refresh_token(raw),
            expires_at=datetime.now(timezone.utc)
            + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    return raw


def _token_response(access_token: str, refresh_raw: str) -> TokenResponse:
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_raw,
        expires_in=settings.access_token_expire_minutes * 60,
    )


# --- endpoints ---------------------------------------------------------------


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> UserOut:
    """Public self-service registration (STUDENT / FACULTY only).

    Privileged roles (STAFF, DEPARTMENT_HEAD, PBL_COORDINATOR, ADMIN) are never
    minted here — they are granted by an ADMIN via the Phase 4 user module.
    """
    email = payload.email.lower()

    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    role_code = payload.role or permissions.DEFAULT_REGISTRATION_ROLE
    role = db.scalar(select(Role).where(Role.code == role_code))
    if role is None:  # pragma: no cover — seed data guarantees the six roles
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Role configuration missing. Run: python -m app.db.seed",
        )

    department: Department | None = None
    if payload.department_code is not None:
        department = db.scalar(
            select(Department).where(Department.code == payload.department_code)
        )
        if department is None or not department.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unknown or inactive department.",
            )

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        roll_no=payload.roll_no,
        phone=payload.phone,
        # Plaintext dies inside this call; only the bcrypt hash is persisted.
        password_hash=hash_password(payload.password),
        role_id=role.id,
        department_id=department.id if department is not None else None,
    )
    db.add(user)
    db.commit()
    return _user_out(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Verify credentials, check account status, issue access + refresh tokens."""
    user = db.scalar(select(User).where(User.email == payload.email.lower()))

    # One uniform failure path for "unknown email" and "wrong password".
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact an administrator.",
        )

    access_token, _ = create_access_token(user.id)
    refresh_raw = _issue_refresh_token(db, user.id)

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    return _token_response(access_token, refresh_raw)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Exchange a valid refresh token for a fresh pair (old one is revoked)."""
    record = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(payload.refresh_token)
        )
    )
    now = datetime.now(timezone.utc)

    if record is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")
    if record.revoked_at is not None:
        # Replay of an already-rotated/revoked token — reject outright.
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Refresh token has been revoked."
        )
    if record.expires_at <= now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Refresh token has expired.")

    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    # Rotation: burn the presented token, hand out a new pair.
    record.revoked_at = now
    access_token, _ = create_access_token(user.id)
    refresh_raw = _issue_refresh_token(db, user.id)
    db.commit()

    return _token_response(access_token, refresh_raw)


@router.post("/logout", response_model=MessageResponse)
def logout(
    payload: LogoutRequest | None = None,
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Revoke refresh token(s). Two credential forms (ARCHITECTURE §9):

    - **Body with ``refresh_token``** — the presented token is the credential;
      no access token needed. Only a token **owned by the authenticated user**
      is revoked (ownership check applies when an access token is present);
      unknown/foreign/already-revoked tokens are answered with the same silent
      ``200 Logged out.`` so nothing about token validity or ownership leaks.
    - **No body** — requires a valid access token (401 otherwise) and revokes
      **all** of the user's sessions ("log out everywhere").
    """
    now = datetime.now(timezone.utc)
    requested = payload.refresh_token if payload is not None else None

    if requested is not None:
        record = db.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_refresh_token(requested),
            )
        )
        if (
            record is not None
            and record.revoked_at is None
            and (current_user is None or record.user_id == current_user.id)
        ):
            record.revoked_at = now
        message = "Logged out."
    else:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        message = "Logged out of all sessions."

    db.commit()
    return MessageResponse(detail=message)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the authenticated user's own safe profile."""
    return _user_out(current_user)

