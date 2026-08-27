"""Authentication security primitives (Phase 3).

Isolated on purpose — nothing else in the codebase touches passwords or JWTs:

- **Password hashing:** bcrypt with per-hash salt (cost 12). Plaintext
  passwords exist only as short-lived function arguments; hashes are never
  logged and never serialised into API responses.
- **JWT access tokens:** HS256 (algorithm configurable), minimal claims only —
  ``sub`` (user UUID), ``type=access``, ``iat``, ``exp``, ``jti`` (unique token
  id, so two tokens minted for the same user in the same second are distinct).
  No email/role/PII in tokens; authorisation data is always re-read from the DB.
- **Refresh tokens:** opaque ``secrets.token_urlsafe`` strings shown to the
  client once; only their SHA-256 digest (64 hex chars → matches the schema's
  ``refresh_tokens.token_hash CHAR(64)``) is persisted, enabling revocation.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings

# --- Password hashing -------------------------------------------------------

_BCRYPT_ROUNDS = 12  # ~250ms per hash on typical dev hardware; tune via review.
_PASSWORD_MAX_BYTES = 72  # bcrypt operates on at most 72 bytes — reject longer.


class PasswordPolicyError(ValueError):
    """Raised when a chosen password violates the documented policy."""


def validate_password_strength(password: str) -> str:
    """Enforce the registration password policy.

    Policy: 8–72 bytes (UTF-8), at least one letter and one digit. Raises
    :class:`PasswordPolicyError` with a user-safe message; returns the password
    unchanged so callers can chain validation.
    """
    if not isinstance(password, str) or len(password.encode("utf-8")) > _PASSWORD_MAX_BYTES:
        raise PasswordPolicyError(f"Password must be at most {_PASSWORD_MAX_BYTES} bytes long.")
    if len(password) < 8:
        raise PasswordPolicyError("Password must be at least 8 characters long.")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise PasswordPolicyError("Password must contain at least one letter and one digit.")
    return password


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt (salted, cost 12)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode(
        "utf-8"
    )


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time bcrypt verification. Malformed hashes simply fail."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        # Corrupt/foreign hash format in the DB — treat as failed login.
        return False


# --- JWT access tokens ------------------------------------------------------


class InvalidTokenError(Exception):
    """Generic JWT failure (bad signature, wrong type, malformed claims)."""


class ExpiredTokenError(InvalidTokenError):
    """The token carried a valid signature but its ``exp`` has passed."""


def create_access_token(
    user_id: uuid.UUID | str, *, expires_delta: timedelta | None = None
) -> tuple[str, datetime]:
    """Mint an access token; returns ``(token, expires_at_utc)``.

    ``expires_delta`` exists for tests (negative delta ⇒ already expired).
    """
    now = datetime.now(timezone.utc)
    lifetime = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    expires_at = now + lifetime
    payload = {
        "sub": str(user_id),  # minimum necessary: opaque user reference only
        "type": "access",
        "iat": now,
        "exp": expires_at,
        # RFC 7519 "jti" — unique per issuance. Guarantees that tokens minted in
        # the same second (e.g. login + immediate refresh) are different JWTs,
        # and gives later phases a stable id for token tracking/revocation.
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, expires_at


def decode_access_token(token: str) -> str:
    """Verify signature/expiry/type and return the subject user id (UUID string).

    Raises :class:`ExpiredTokenError` / :class:`InvalidTokenError`; mapping to
    HTTP responses is the API layer's job.
    """
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],  # pinned — never "alg" from the token
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise ExpiredTokenError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError("Could not validate credentials") from exc

    if claims.get("type") != "access":
        raise InvalidTokenError("Could not validate credentials")
    subject = claims.get("sub")
    try:
        uuid.UUID(str(subject))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidTokenError("Could not validate credentials") from exc
    return str(subject)


# --- Refresh tokens ---------------------------------------------------------


def generate_refresh_token() -> str:
    """256 bits of CSPRNG entropy, URL-safe (≈64 chars). Shown to client ONCE."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """SHA-256 hex digest of the raw token — exactly what ``token_hash`` stores."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
