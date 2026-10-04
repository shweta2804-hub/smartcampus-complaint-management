# SmartCampus — API Documentation

> Phase 3 scope: health + authentication endpoints and the RBAC foundation.
> Later phases extend this document as they deliver complaint, Smart Engine,
> analytics, dashboard, SLA/escalation, notifications and audit endpoints
> (see `DEVELOPMENT_PLAN.md` → "Phase Progress Log"). The RBAC matrix at the
> end of this document covers the full Phases 1–19 route surface.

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

## SmartCampus reference areas

The system is organised around the approved college areas (reference data in
the seeded `departments` and `complaint_categories` tables — the database is the
source of truth):

- PBL Management
- Classroom Maintenance
- Laboratory
- Attendance / Examination (Academic)
- IT Support (IT & Portal)
- Library
- Campus Facilities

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

## Phase 4 — Users, Departments, Categories

> Phase 4 delivers the management layer for reference data. Reads are for any
> authenticated user; mutations are ADMIN-only (per `DEVELOPMENT_PLAN.md`
> Phase 4 "admin-only mutators"). `DEPARTMENT_HEAD` gains department-scoped
> visibility. No complaint logic is implemented in this phase.

### Users

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `GET /users` | required | ADMIN (all) · DEPARTMENT_HEAD (own dept) |
| `POST /users` | required | ADMIN |
| `GET /users/{id}` | required | self · ADMIN · DEPARTMENT_HEAD (own dept) |
| `PATCH /users/{id}` | required | self (`full_name`,`phone`) · ADMIN (+`role_code`,`department_code`,`is_active`) |
| `GET /roles` | required | any |

- **Create** accepts any seeded `role_code` (the controlled path for privileged
  roles) → `409` duplicate email, `422` unknown role/inactive department.
- **Update** — students/faculty may edit only their own `full_name`/`phone`;
  touching `role_code`/`department_code`/`is_active` or another user → `403`
  (privilege-escalation guard). ADMIN may change roles/departments/status.
- Responses use the safe `UserOut` shape — password/token material is never
  serialised.
- Deactivating a user (`is_active=false`) immediately blocks new logins and all
  authenticated requests (Phase 3 `get_current_user` re-checks status).

### Departments

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `GET /departments` | required | any (filters: `is_active`, `q`) |
| `POST /departments` | required | ADMIN |
| `GET /departments/{id}` | required | any |
| `PATCH /departments/{id}` | required | ADMIN |
| `GET /departments/{id}/users` | required | ADMIN · DEPARTMENT_HEAD (own dept) |

- `code` is immutable; unique `code` and `name` are enforced → `409` on
  duplicate. `head_user_id` must reference an existing, active user → `422`.

### Complaint categories

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `GET /categories` | required | any (filters: `department_id`, `department_code`, `is_active`) |
| `POST /categories` | required | ADMIN |
| `GET /categories/{id}` | required | any |
| `PATCH /categories/{id}` | required | ADMIN |

- `code` is immutable; unique code → `409`. `default_department_id` must be an
  existing, active department (NOT NULL + RESTRICT in the schema) → `422`.

## Phase 5 — Complaint Management

> Phase 5 implements the complaint lifecycle on the Phase 2 schema (no new
> tables, no migration). The Smart Engine (classification, priority, routing,
> assignment, duplicates, SLA) plugs in during Phases 7–11; nothing here depends
> on it. Attachment metadata already exists in the schema, but the upload flow
> arrives with the Phase 6 `StorageService` — PostgreSQL stores metadata only.

### Complaints

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `POST /complaints` | required | any active role (reporter = authenticated user) |
| `GET /complaints` | required | own · department (STAFF/HEAD) · PBL area (PBL Coordinator) · all (ADMIN) |
| `GET /complaints/{id}` | required | same scope as list |
| `PATCH /complaints/{id}` | required | STAFF · DEPARTMENT_HEAD (own dept) · ADMIN |
| `PATCH /complaints/{id}/status` | required | STAFF · DEPARTMENT_HEAD (own dept) · ADMIN |
| `POST /complaints/{id}/resolve` | required | STAFF · DEPARTMENT_HEAD (own dept) · ADMIN |
| `POST /complaints/{id}/comments` | required | any role with access (internal notes: management roles only) |
| `GET /complaints/{id}/comments` | required | same scope as list (internal notes hidden from regular reporters) |
| `GET /complaints/{id}/status-history` | required | same scope as list |

- **Create** accepts only user-meaningful fields (`title`, `description`,
  `category_id`, `issue`, `location`, `department_id`, `severity`,
  `affected_users_count`, `priority`). Every other field is excluded from the
  schema (`extra="forbid"` → `422`), so no client can set the reporter, status,
  assignee, priority score or SLA/duplicate fields at creation.
- **List filters:** `status`, `priority`, `severity`, `category_id`,
  `department_id`, `reported_by`, `assignee_id`, `location` (ILIKE), and
  `created_from`/`created_to`; `page`/`limit` (`limit ≤ 100`). The SQL query is
  permission-scoped by role *before* filters are applied — the full table is
  never loaded into Python.
- **Status flow:** only management roles may transition status. Every
  transition appends a `complaint_status_history` row (`from`, `to`, actor,
  comment). `resolved_at` is stamped on RESOLVED/CLOSED and cleared when
  reopened; a same-status or already-resolved transition → `422`.
- **Updates:** permitted fields may be patched (`null` clears the optional
  fields; `department_id` cannot be nulled); protected/system fields on PATCH →
  `422`. Every mutation writes an `audit_logs` row (old/new values) — snapshots
  never carry password or token material.
- **Security:** object-level IDOR checks on every read and mutation (denial →
  `403`, never a data leak); reporter integrity on create; inactive users are
  rejected on every request; unauthenticated access → `401`.

## Phase 6 — Attachments + Storage Abstraction

> Phase 6 makes complaint attachments real. Files live in a **storage
> provider** behind the `StorageService` ABC (`local` disk in development,
> any S3-compatible store — MinIO dev container or AWS S3 — via `s3`); the
> PostgreSQL `complaint_attachments` table (created in Phase 2) stores **only
> metadata** (file name, media type, provider, object key, size, sha256). The
> provider is selected by `STORAGE_PROVIDER` — a configuration change, never a
> code change.

### Storage providers

| Provider | Files | Selected by |
| -------- | ----- | ----------- |
| `LocalStorage` | `app/providers/storage/local.py` | `STORAGE_PROVIDER=local` (default) |
| `S3Storage`    | `app/providers/storage/s3.py`   | `STORAGE_PROVIDER=s3` |

- Factory `get_storage_service()` (`app/providers/storage/factory.py`) builds
  the configured provider; routes never import a concrete provider.
- `LocalStorage` writes under `STORAGE_DIR` (default `uploads/`, git-ignored);
  object keys are **server-generated UUIDs**, so a client filename never
  becomes a filesystem path.
- `S3Storage` uses boto3 against `STORAGE_BUCKET`, optional
  `STORAGE_ENDPOINT_URL` (MinIO/AWS-compatible), `STORAGE_REGION` and optional
  `STORAGE_ACCESS_KEY`/`STORAGE_SECRET_KEY` (empty → boto3 credential chain).
  Dev MinIO runs with `docker compose --profile storage up -d minio`.

### Attachment endpoints

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `POST /complaints/{id}/attachments` | required | any role with access to the complaint |
| `GET /attachments/{id}/download` | required | same scope as the owning complaint |

- **Upload** is `multipart/form-data` (`file` field). Validation before any
  byte is persisted: extension allowlist (`.jpg/.jpeg/.png/.gif/.webp` images,
  `.pdf`, `.txt`, `.csv`), declared media type must match the extension, magic
  bytes are sniffed for binary types, size cap `UPLOAD_MAX_SIZE_BYTES`
  (default 10 MB) → `413`, empty files → `422`. Rejections of the type are
  `415 Unsupported Media Type`.
- The **same content** (identical sha256) cannot be attached twice to one
  complaint → `409` (also enforced by a unique index in the schema). The
  stored `sha256_hash` lets anyone verify byte-for-byte integrity after
  download.
- **Download** is the authenticated, RBAC-scoped route only — files never get
  a public URL. Object-level access control is the complaint's own visibility
  rule (reporter / department staff+head / admin / PBL area), so a user cannot
  download an attachment for a complaint they may not view (`403`). A metadata
  row whose stored object is missing → `404`.
- **Audit:** every upload appends a `COMPLAINT.ATTACHMENT` `audit_logs` row
  (attachment id, file name, size, provider — never file content).
- **Security notes:** `Content-Disposition` forces a download (no inline HTML
  execution); client filenames are sanitised to a portable basename; download
  headers quote the filename for non-ASCII names; `UploadFile` is read fully
  into memory only after the application-level `_validate_attachment` checks
  (extension allow-list, declared-type match, magic-byte sniff, size cap) pass.

## Phase 7 — Smart Classification

> Phase 7 adds a deterministic, explainable **rule-based** classifier to the
> Smart Engine — no ML/LLM/external APIs. It runs as a **gap-filler** inside
> `POST /complaints` and is also exposed as a preview endpoint.

### Algorithm (step by step)

1. **Normalize** — combine title + description, lowercase, strip punctuation, collapse whitespace (`app/utils/text.py`).
2. **Tokenize** — split into word tokens (no stemming).
3. **Vote** — for each seeded category, count how many of its YAML keywords (single-word = exact token match; multi-word = substring match) appear in the text.
4. **Winner** — category with the most matched keywords; ties broken by YAML declaration order (stable & explainable). Common filler words (`not`, `working`, `broken`, …) are enumerated but can never decide a winner by themselves.
5. **Confidence** = winner keyword hits ÷ total distinct words (0.0 when nothing matched).
6. **Extraction** — simple regexes pull `issue` (noun before "is not working") and `location` (room number like `D204`, or named buildings).

Keyword rules live in `app/smart/data/categories.yaml` and reference the DB category codes — the classifier never invents categories.

### Endpoints

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `POST /smart/classify` | required | any authenticated user (preview) |

- **Preview:** `POST /smart/classify` takes `{title, description}` and returns `category_code`, `confidence`, `matched_keywords`, `issue`, `location`. Useful for debugging the classifier from Swagger UI.

### Integration with `POST /complaints`

- If the reporter **explicitly** chose `category_id`, the classifier is **not** consulted for the category — the manual choice always wins.
- If `category_id` is **omitted**, the classifier fills in the category (looked up from the seeded DB), plus any blank `issue`/`location` fields.
- The classifier **never overwrites** an explicitly-provided field.

## Phase 8 — Priority Engine

> Phase 8 adds a deterministic, explainable **rule-based** priority engine — no
> ML/LLM/external APIs. Like classification, it runs as a **gap-filler** inside
> `POST /complaints` and is exposed as a preview endpoint.

### Scoring (step by step)

`priority_score = severity + urgency + category_risk + scale`

1. **Severity** — the reporter-chosen severity is worth `LOW 0 · MEDIUM 1 · HIGH 2 · CRITICAL 3`.
2. **Urgency bonus** — `+2` when any urgency keyword (`urgent`, `immediately`, `emergency`, `asap`, `serious`, `dangerous`, `fire`, `flooding`, `electric shock`, `critical`, `right now`, …) appears in the normalized title + description.
3. **Category risk** — `+2` for safety-critical categories (`HOSTEL`, `INFRASTRUCTURE`, `LABORATORY`), `+1` for any other known category, `0` when unknown.
4. **Scale bonus** — `+1` when `affected_users_count ≥ 10`, `+2` when `≥ 100`.

### Tier mapping

| Total score | Priority |
| ----------- | -------- |
| ≤ 1 | `LOW` |
| 2–3 | `MEDIUM` |
| 4–6 | `HIGH` |
| ≥ 7 | `CRITICAL` |

Every result includes a human-readable `explanation`, e.g.
`severity=HIGH (2.0), urgency=fire (+2.0), category_risk=LABORATORY (+2.0), scale=50 users (+1.0) -> total=7.0 -> CRITICAL`.

### Endpoints

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `POST /smart/priority` | required | any authenticated user (preview) |

- **Preview:** `POST /smart/priority` takes `{title, description, severity?, affected_users_count?, category_code?}` and returns `priority`, `score`, the four factor scores, `urgency_matched` and `explanation`. Nothing is persisted.

### Integration with `POST /complaints`

- If the reporter **explicitly** provided `priority`, the engine is **not** run — the manual choice always wins and `priority_score` stays `null`.
- Otherwise the engine computes `priority` + `priority_score` and stores the factor breakdown in the existing `priority_elements` JSONB column (no migration).
- The engine reuses the Phase 7 classification's `category_code` when the category was auto-classified, or looks up the code of an explicitly chosen category — the classifier is never re-run.

## Phase 9 — Routing + Staff Assignment

> Phase 9 closes the human-loop of the Smart Engine flow (classify →
> prioritize → **route → assign**). Routing is deterministic and DB-driven:
> every category carries a `default_department_id`, so no departments are ever
> invented. Assignment is deterministic workload balancing. Both decisions are
> explainable, audited, and stored in the Phase 2 `assignment_history` table.

### Routing (step by step)

1. **Category default** — if the complaint has a category, the target is that category's configured `default_department` (e.g. PBL complaint → PBL Management; projector complaint → Classroom Maintenance).
2. **Fallback** — a category-less complaint (or one with an unmapped category) routes to the seeded General department (`OTHER`).
3. The resolved department must exist and be active, otherwise the API returns **409** — departments are never invented.

### Assignment (step by step)

1. **Candidates** — active `STAFF` users of the routed department (role check via the seeded roles table).
2. **Winner** — the candidate with the lowest number of *open* assigned complaints (open = status in SUBMITTED / CLASSIFIED / ASSIGNED / IN_PROGRESS / ESCALATED; RESOLVED, REJECTED and CLOSED no longer load a staff member).
3. **Tie-break** — smallest user id (string form): stable, independent of DB ordering.
4. **No candidates** — the API returns **409** with an actionable message.

### Endpoints

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `POST /complaints/{id}/assign` | required | ADMIN · STAFF / DEPARTMENT_HEAD of the complaint's department |
| `GET /staff/workload` | required | ADMIN (any/all departments) · DEPARTMENT_HEAD (own department only) |

- **AUTO** (`assignee_id` omitted): route via the category's default department (the complaint moves only if it was filed elsewhere) and assign the least-busy staff member. 409 when that department has no eligible staff.
- **MANUAL / REASSIGNED** (`assignee_id` given): assign the named staff member — must be an *active STAFF user of the complaint's department* (wrong-department / inactive / non-staff / unknown → **422**); the type becomes REASSIGNED when the complaint already had an assignee. Manual assignment never moves the complaint between departments.
- **Response** is the updated complaint (`assigned_to`, `status`, `department`); every assignment also appends an `assignment_history` row (`assignment_type`, `status` PENDING, `notes`), a first-time assignment adds a SUBMITTED/CLASSIFIED → ASSIGNED `complaint_status_history` row, and a `COMPLAINT.ASSIGN` audit entry records old/new assignee plus the routing rule and reason.
- **Workload rows** are ordered least-busy first (open count, then name, then id) and include the staff member's department and open count.

## Phase 10 — Duplicate Complaint Detection

> Phase 10 adds explainable duplicate detection to the Smart Engine flow
> (classify → prioritize → route → assign → **de-duplicate**). Similarity is
> token-Jaccard — simple to compute and easy to defend in a viva. Detection is
> informational: a duplicate is flagged and grouped, never blocked.

### Algorithm (step by step)

1. **Tokenize** — the new complaint's title + description are normalized and tokenized with the Phase 7 `normalize`/`tokenize` helpers.
2. **De-noise** — stopwords (`the`, `is`, `not`, `and`, …) and single characters are dropped; the remaining "meaningful tokens" form the set `A`.
3. **Candidate scope** — existing complaints that are **non-terminal** (RESOLVED/REJECTED/CLOSED excluded), never the complaint itself, and — when the category is known — only the same category.
4. **Score** — each candidate's meaningful-token set `B` is compared with `similarity = |A ∩ B| / |A ∪ B|` (Jaccard; 0.0 when both sets are empty).
5. **Decide** — the highest-scoring candidate is a duplicate when `similarity ≥ DUPLICATE_SIMILARITY_THRESHOLD` (default **0.55**, env-configurable). Ties resolve to the earliest-created complaint (stable).

### Endpoints

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `POST /smart/duplicate` | required | any authenticated user (preview) |

- **Preview:** `POST /smart/duplicate` takes `{title, description, category_id?, exclude_complaint_id?}` and returns `is_duplicate`, `similarity_score`, `matched_complaint_id` and a `reason` sentence. Nothing is persisted.

### Integration with `POST /complaints`

- Detection runs **after** the complaint row is created and never blocks it — the response is always `201`.
- On a match the complaint is stored with `is_duplicate = true` and `master_incident_id = <master id>`, a `duplicate_groups` row is written (`matched_by = JACCARD`, similarity score), and the `COMPLAINT.CREATE` audit entry gains a `duplicate_of` field. No match → both fields stay `null`/`false` and no group row is written.
- Uses only existing Phase 2 tables (`complaints.is_duplicate`, `complaints.master_incident_id`, `duplicate_groups`) — no migration.

## Endpoint → RBAC matrix (Phases 1–19, verified against `backend/app/api/v1/`)

Conventions: `required` = `require_authenticated_user` (any active role, plus
object-level checks where noted); `ADMIN` = `require_admin`; named pairs use
`require_roles(...)`. Complaint read/manage checks are `_ensure_view` /
`_ensure_manage` in `complaints.py`: view = reporter (own) + ADMIN (all) +
STAFF/DEPARTMENT_HEAD (own department) + PBL_COORDINATOR (PBL_MANAGEMENT
department); manage = ADMIN + STAFF/DEPARTMENT_HEAD of the complaint's
department.

| Endpoint | Auth | Roles |
| -------- | ---- | ----- |
| `GET /health/live` | public | — |
| `POST /auth/register` | public | self-service: `STUDENT`, `FACULTY` only |
| `POST /auth/login` | public | — |
| `POST /auth/refresh` | refresh token in body | any |
| `POST /auth/logout` | access token and/or refresh token | any |
| `GET /auth/me` | required | any active role |
| `GET /users` | required + list guard | ADMIN (all); DEPARTMENT_HEAD (own department); others 403 |
| `POST /users` | ADMIN | ADMIN |
| `GET /users/{user_id}` | required + view guard | self; ADMIN (all); DEPARTMENT_HEAD (own department); others 403 |
| `PATCH /users/{user_id}` | required + update guard | self (full_name/phone only); ADMIN (all fields); others 403 |
| `GET /roles` | required | any active role |
| `GET /departments` | required | any active role |
| `POST /departments` | ADMIN | ADMIN |
| `GET /departments/{department_id}` | required | any active role |
| `PATCH /departments/{department_id}` | ADMIN | ADMIN |
| `GET /departments/{department_id}/users` | required + member guard | ADMIN (any); DEPARTMENT_HEAD (own department); others 403 |
| `GET /categories` | required | any active role |
| `POST /categories` | ADMIN | ADMIN |
| `GET /categories/{category_id}` | required | any active role |
| `PATCH /categories/{category_id}` | ADMIN | ADMIN |
| `GET /dashboard/student` | required | own complaints (reported_by = caller) |
| `GET /dashboard/staff` | required | own work queue (assigned_to = caller) |
| `GET /dashboard/admin` | required | RBAC-scoped overview (DEPARTMENT_HEAD pinned to own department) |
| `POST /complaints` | required | any active role (reported_by = caller) |
| `GET /complaints` | required | RBAC-scoped list (reporter / department / all / PBL area) |
| `GET /complaints/{complaint_id}` | required + view guard | reporter + ADMIN + STAFF/DEPARTMENT_HEAD (own department) + PBL_COORDINATOR (PBL area) |
| `PATCH /complaints/{complaint_id}` | required + manage guard | ADMIN + STAFF/DEPARTMENT_HEAD (own department) |
| `PATCH /complaints/{complaint_id}/status` | required + manage guard | ADMIN + STAFF/DEPARTMENT_HEAD (own department) |
| `POST /complaints/{complaint_id}/resolve` | required + manage guard | ADMIN + STAFF/DEPARTMENT_HEAD (own department) |
| `POST /complaints/{complaint_id}/comments` | required + view guard; internal needs manage guard | public: anyone with view; internal: ADMIN + STAFF/DEPARTMENT_HEAD (own department) |
| `GET /complaints/{complaint_id}/comments` | required + view guard | view guard (internal notes hidden from non-management) |
| `GET /complaints/{complaint_id}/status-history` | required + view guard | view guard |
| `POST /complaints/{complaint_id}/attachments` | required + view guard | anyone with view (duplicate content → 409) |
| `GET /attachments/{attachment_id}/download` | required + view guard | anyone with view of the owning complaint |
| `POST /complaints/{complaint_id}/assign` | required + manage guard | ADMIN + STAFF/DEPARTMENT_HEAD (own department) |
| `GET /staff/workload` | required + workload guard | ADMIN (any/all departments); DEPARTMENT_HEAD (own department); others 403 |
| `GET /sla-rules` | required | any active role |
| `POST /sla-rules` | ADMIN | ADMIN |
| `GET /sla-rules/{rule_id}` | required | any active role |
| `PATCH /sla-rules/{rule_id}` | ADMIN | ADMIN |
| `GET /complaints/{complaint_id}/sla` | required + view guard | view guard |
| `POST /complaints/{complaint_id}/escalate` | required + manage guard | ADMIN + STAFF/DEPARTMENT_HEAD (own department) |
| `POST /sla-rules/run-escalation-pass` | ADMIN | ADMIN |
| `POST /smart/classify` | required | any active role (preview) |
| `POST /smart/priority` | required | any active role (preview) |
| `POST /smart/duplicate` | required | any active role (preview) |
| `GET /notifications` | required | own inbox only |
| `POST /notifications/{notification_id}/read` | required | own notification only (others 404) |
| `GET /api/v1/analytics/overview` | required | DEPARTMENT_HEAD, ADMIN (others 403) |
| `GET /audit` | required | ADMIN (all); others scoped to own/visible complaints + own actions |
| `GET /health/live` | public | — |
| `GET /health/queue` | public | — |