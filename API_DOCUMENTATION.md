# SmartCampus — API Documentation

> Phase 3 scope: health + authentication endpoints and the RBAC foundation.
> Later phases extend this document as they deliver complaint, Smart Engine and
> analytics endpoints (see `DEVELOPMENT_PLAN.md`).

Base URL (local dev): `http://localhost:8000/api/v1`
Interactive docs: `http://localhost:8000/docs` (OpenAPI JSON: `/openapi.json`)

All request/response bodies are JSON. Timestamps are UTC ISO-8601 (`TIMESTAMPTZ`).

## Conventions

- **Authentication:** `Authorization: Bearer <access_token>` header; tokens are
  issued by `POST /auth/login` (registration does not auto-login).
- **Roles:** `STUDENT`, `FACULTY`, `STAFF`, `DEPARTMENT_HEAD`, `PBL_COORDINATOR`,
  `ADMIN` — natural keys of the seeded `roles` table (`DATABASE_SCHEMA.md`).
- **Error shape:** `{"detail": "<message>"}` (Pydantic validation errors carry
  field details). Auth failures are deliberately generic — responses never
  reveal whether an account exists or *why* a token was rejected.

| Status | Meaning |
| ------ | ------- |
| 400 | Malformed request (bad JSON) |
| 401 | Not authenticated / bad credentials / invalid or expired token |
| 403 | Authenticated but not allowed (inactive account, missing role) |
| 404 | Unknown resource |
| 409 | Conflict (duplicate email) |
| 422 | Validation error (field-level details included) |

## Health

### `GET /health/live` — public
Liveness probe. **200**

```json
{"status": "ok", "service": "smartcampus-api", "version": "0.1.0", "environment": "development"}
```

## Authentication

### `POST /auth/register` — public
Self-service sign-up. Only `STUDENT` (default) and `FACULTY` may be requested;
privileged roles are granted by an ADMIN via the Phase 4 user module.

Request fields:

| Field | Type | Rules |
| ----- | ---- | ----- |
| `full_name` | string | required, 2–150 chars |
| `email` | string | required, valid email, stored lowercased |
| `password` | string | required, 8–72 bytes, ≥1 letter and ≥1 digit |
| `role` | string? | optional, `STUDENT` or `FACULTY` |
| `department_code` | string? | optional, must match an active department |
| `roll_no` | string? | optional, ≤32 chars |
| `phone` | string? | optional, ≤20 chars |

**201** → safe profile (`UserOut`: `id`, `email`, `full_name`, `roll_no`,
`phone`, `role`, `department`, `is_active`, `last_login_at`, `created_at` —
password material is never serialised).
**409** email already exists (case-insensitive) · **422** validation error.

### `POST /auth/login` — public
Request: `{"email": "...", "password": "..."}`

**200** → `TokenResponse`:

```json
{
  "access_token": "<JWT>",
  "refresh_token": "<opaque one-time secret>",
  "token_type": "bearer",
  "expires_in": 1800
}
```

**401** `Incorrect email or password.` — identical for unknown emails (no
account enumeration) · **403** `This account has been deactivated…` (only after
correct credentials, so account state cannot be probed).

Access-token JWT: HS256, claims `sub` (user UUID), `type=access`, `iat`, `exp`,
`jti` (unique token id). Lifetime `ACCESS_TOKEN_EXPIRE_MINUTES` (default 30);
secret and algorithm come from `JWT_SECRET_KEY` / `JWT_ALGORITHM` environment
variables — never from code.

### `POST /auth/refresh` — public (token in body)
Request: `{"refresh_token": "<raw>"}`

Refresh tokens are opaque 384-bit CSPRNG strings shown to the client once; only
their SHA-256 digest is persisted (`refresh_tokens.token_hash`, unique) with
expiry `REFRESH_TOKEN_EXPIRE_DAYS` (default 7). **Rotation:** the presented
token is revoked and a fresh pair is issued, so a replayed token is rejected.

**200** → new `TokenResponse` · **401** invalid / revoked (`Refresh token has
been revoked.`) / expired (`Refresh token has expired.`) / deactivated user.

### `POST /auth/logout`
- **Body `{"refresh_token": "<raw>"}`** — the presented token is the credential
  (access token optional). Revokes that session only if it is owned by the
  authenticated user; unknown/foreign/already-revoked tokens receive the same
  silent **200** `{"detail": "Logged out."}` — nothing leaks.
- **No body** — requires a valid access token (**401** otherwise) and revokes
  **all** of the user's sessions: `{"detail": "Logged out of all sessions."}`.

### `GET /auth/me` — authenticated
**200** → `UserOut` for the bearer token. **401** missing/garbage/expired token
(`Not authenticated` / `Could not validate credentials` / `Token has expired`)
or deactivated account (checked on every request, not only at login).

## RBAC foundation

Reusable FastAPI dependency factories (`app/api/v1/dependencies.py`) guard every
protected route — never ad-hoc role checks inside handlers:

| Dependency | Allows |
| ---------- | ------ |
| `get_current_user` / `require_authenticated_user` | any authenticated, active user |
| `get_optional_current_user` | non-raising variant → `User \| None` |
| `require_roles(*codes)` | allow-list of role codes, else 403 |
| `require_admin` | `ADMIN` only |

Role groups (`app/core/permissions.py`): self-registration `STUDENT`/`FACULTY`;
resolvers `STAFF`; department-scoped `DEPARTMENT_HEAD`; PBL programme
`PBL_COORDINATOR`; system administrators `ADMIN`. Semantics: **401** =
unauthenticated (no/invalid credentials), **403** = authenticated but role not
in the allow-list — roles are an allow-list, not a hierarchy.

## Endpoint → RBAC matrix (Phase 3)

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `GET /health/live` | public | — |
| `POST /auth/register` | public | self-service: `STUDENT`, `FACULTY` only |
| `POST /auth/login` | public | — |
| `POST /auth/refresh` | refresh token in body | any |
| `POST /auth/logout` | access token and/or refresh token | any |
| `GET /auth/me` | required | any active role |