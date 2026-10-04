# SmartCampus

**SmartCampus: A Cloud-Based Intelligent College Complaint & Issue Management System**

A final-year B.Tech Cloud Computing project. A React + FastAPI + PostgreSQL platform where students, faculty, staff, PBL coordinators, department heads, and admins report, auto-classify, route, assign, track, resolve, and analyze college complaints — powered by an explainable **Smart Engine** and built on a **cloud-provider-independent** architecture.

> **Status:** Phases 1–19 complete (architecture/setup, database, authentication, management layer, complaint lifecycle, storage + attachments, deterministic Smart Engine, SLA + escalation, Redis + background worker, notifications, dashboards, analytics + audit, Docker/production hardening, first-cloud-deployment prep, monitoring + health checks, testing + security hardening) plus the role-aware React frontend demo, as of 2026-10-03.
> Phases are implemented one at a time — see `DEVELOPMENT_PLAN.md` → "Phase Progress Log".
> **Validated baseline:** 474 backend tests collected (473 passed, 1 skipped — the S3 live test skips when `TEST_S3_ENDPOINT` is unset), `tsc --noEmit` clean, `vite build` green, and six healthy Docker Compose services (`api`, `worker`, `db`, `redis`, `minio`, `frontend`).

## Highlights

- Role-based portals: Student, Faculty, Staff, Department Head, PBL Coordinator, Admin
- Smart Engine (deterministic, explainable — no external LLM dependency):
  - Automatic complaint classification (category + issue + location extraction)
  - Priority calculation (severity, affected users, location importance, pending time)
  - Duplicate detection with master-incident grouping
  - Automatic department routing and staff assignment
- Configurable SLA rules, reminders, breach detection and escalation
- Cloud-provider-independent design:
  - Storage: `local` (dev) / S3-compatible `s3` (cloud) behind `StorageService`
  - Queue: `redis` (Semester 1) / `sqs` (Semester 2) behind `QueueService`
  - Email: `console` / `smtp` / HTTP provider behind `EmailService`
- Event-driven background processing (notifications, SLA watchdog, escalation, analytics)
- Dockerized local development with a single `docker compose up`
- Planned cloud deployment target: **Oracle Cloud** (not yet deployed — see "Production / deployment notes"); Kubernetes, autoscaling, CI/CD in **Semester 2**

## Tech Stack

| Layer        | Technology                                                              |
| ------------ | ----------------------------------------------------------------------- |
| Frontend     | React, Vite, TypeScript — fetch-based API client, state-driven routing   |
| Backend      | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, Pydantic-Settings  |
| Database     | PostgreSQL 16                                                            |
| Message bus  | Redis (dev + Semester 1); SQS abstraction-ready                          |
| Auth         | JWT access/refresh tokens, bcrypt password hashing, RBAC dependencies    |
| Storage      | `StorageService` → `LocalStorage` / `S3Storage` (metadata in PostgreSQL) |
| Worker       | Separate background process consuming queue events                        |
| Testing      | Pytest + FastAPI `TestClient`; coverage for smart engine & API           |
| Containers   | Docker, Docker Compose                                                    |
| Cloud        | Oracle Cloud Always Free (planned deployment target; not yet deployed)  |

## Repository Structure

```
smartcampus/
├── README.md · ARCHITECTURE.md · DEVELOPMENT_PLAN.md · DATABASE_SCHEMA.md
├── .gitignore · .env.example · docker-compose.yml
├── backend/                        # FastAPI modular monolith + worker
│   ├── Dockerfile · requirements.txt · pytest.ini · alembic.ini
│   ├── alembic/                    # migrations (env.py + versions/, Phase 2)
│   └── app/
│       ├── main.py                 # app factory, CORS, single /api/v1 router
│       ├── core/config.py          # env-driven settings (pydantic-settings)
│       ├── db/                     # base (naming convention) · session · seed
│       ├── models/                 # SQLAlchemy 2 ORM, one file per aggregate
│       ├── api/v1/                 # routers (auth, users, complaints, SLA, analytics, ...)
│       ├── worker/worker.py        # queue consumer + SLA sweep scheduler
│       └── tests/                  # pytest suite (API, smart engine, DB, security)
└── frontend/                       # React + Vite + TypeScript
    ├── Dockerfile · nginx/default.conf · package.json · tsconfig.json · vite.config.ts
    └── src/                        # App shell, Layout, role-aware pages (live API data)
```

Created in later phases: `docker-compose.prod.yml` + `.env.production.example`
(Phase 16 production overlay), the `scripts/` helper directory, and the dedicated
one-shot `migrate` service. A standalone `CLOUD_DEPLOYMENT.md` is **not** part of
the current repository — deployment notes live in this README and in the
DEVELOPMENT_PLAN Phase Progress Log.

## Current Status — Phases 1–19 complete (see the banner at the top; details for Phases 1–10 below, Phases 11–19 in `DEVELOPMENT_PLAN.md` → "Phase Progress Log")

Phase 1 (2026-08-23):

- FastAPI backend skeleton + **separate worker process skeleton** (two-process container layout).
- `GET /api/v1/health/live` → `200 {"status":"ok","service":"smartcampus-api","version":"0.1.0","environment":"development"}`.
- Environment-driven `Settings` (`backend/app/core/config.py`) — provider choices via environment variables, no cloud SDKs, nothing hardcoded.
- React (Vite + TypeScript) frontend skeleton that renders the project title and polls the API health endpoint.
- Dockerfiles (backend, frontend) and a `docker-compose.yml` skeleton: `api`, `worker`, `db` (postgres:16), `redis` (redis:7), `frontend` (nginx).

Phase 2 (2026-08-23):

- Full documented schema implemented as **SQLAlchemy 2 ORM models** (`app/models/`, one file per aggregate): 14 tables — roles, users, departments, complaint_categories, complaints, complaint_attachments, assignment_history, complaint_comments, complaint_status_history, sla_rules, notifications, duplicate_groups, audit_logs, refresh_tokens.
- **UUID PKs** (`gen_random_uuid()` server default), **TIMESTAMPTZ** timestamps, native PG ENUM types (`smartstatus`, `smartpriority`, `smartseverity`), FKs with explicit delete behaviour, CHECK constraints, and hot-path indexes (incl. a partial index on active users per department).
- **Alembic** wired to app settings: initial revision `469efd093aa6` creates enums + all tables + indexes + the `SC-YYYY-<seq>` ticket-number trigger; `upgrade head` / `downgrade base` verified against the Docker PostgreSQL.
- Migrations are applied by a dedicated one-shot `migrate` service (Phase 16) that runs `alembic upgrade head`; `api` and `worker` wait for it to complete (`service_completed_successfully`) — the API does **not** run migrations on every startup.
- Idempotent **seed framework** (`python -m app.db.seed`): 6 roles, 13 departments, 13 categories, 4 SLA rules.
- Database tests added (`tests/test_db_migrations.py`, `tests/test_db_models.py`, `tests/test_db_seed.py`): schema after migration, migration round-trip, relationships, FK/uniqueness/CHECK enforcement, trigger, seed idempotency — they auto-skip when no PostgreSQL is reachable.

Phase 3 (2026-08-27):

- **Authentication + RBAC** on the Phase 2 schema — no migration required (the `refresh_tokens` table and `users.last_login_at` already exist).
- `POST /auth/register` (self-service STUDENT/FACULTY only; duplicate → 409; privileged roles refused), `POST /auth/login` (generic 401 — no account enumeration; 403 for deactivated accounts), `POST /auth/refresh` (rotating opaque tokens stored as SHA-256 digests), `POST /auth/logout` (presented-token or all-sessions revocation, ownership-scoped), `GET /auth/me`.
- JWT access tokens (HS256, `sub`/`type`/`iat`/`exp`/`jti`), secret + lifetimes from environment; bcrypt (cost 12) password hashing; deactivated users are rejected at login **and** on every authenticated request.
- Reusable dependency factories: `get_current_user`, `get_optional_current_user`, `require_roles(...)`, `require_admin` — every future route composes these.
- `API_DOCUMENTATION.md` created (endpoint reference + RBAC matrix); frontend auth foundation added (login/registration forms, session state, fetch client with transparent token refresh).

Phase 4 (2026-08-27):

- **Management layer** for users, roles, departments and complaint categories — reusing the Phase 2 models and Phase 3 RBAC (no schema changes, no new migration).
- Users: `GET/POST /users`, `GET/PATCH /users/{id}` + `GET /roles`. Students/faculty may read/edit their own profile; ADMIN lists/creates/updates any user (the controlled path for privileged roles — no self-promotion); DEPARTMENT_HEAD lists/reads users in their own department. Safe `UserOut` serializer → password/token material never exposed; deactivation blocks login and all authenticated requests.
- Departments: `GET /users…/departments` list/get, `POST/PATCH` (ADMIN), `GET /departments/{id}/users` (ADMIN or own dept head). Immutable unique `code`, validated `head_user_id`.
- Categories: `GET/POST /categories`, `GET/PATCH /categories/{id}`, `POST/PATCH` ADMIN-only. Immutable unique `code`; `default_department_id` validated against an active department; filterable by department.
- Reference areas (PBL Management, Classroom Maintenance, Laboratory, IT & Portal, Library, etc.) live in the seeded reference data — the database is the single source of truth.
- 121 pytest tests green (86 prior + 35 Phase 4); frontend adds role-aware reference-data views (departments, categories, roles, department members).

Phase 5 (2026-08-30):

- **Complaint management** — full lifecycle on the Phase 2 schema (no new migration: all 14 tables and the `SC-YYYY-seq` ticket-number trigger already existed).
- `POST /complaints` — the authenticated user is always the reporter; protected system fields (`status`, `priority_score`, `assigned_to`, SLA/duplicate fields, …) are rejected with 422. `GET /complaints` — RBAC-scoped list with filters (status, priority, severity, category, department, reporter, assignee, location ILIKE, created-range) + pagination. `GET /complaints/{id}` — IDOR-protected detail.
- `PATCH /complaints/{id}` permitted-field updates (STAFF/DEPARTMENT_HEAD dept-scoped, ADMIN, audited old/new); `PATCH /complaints/{id}/status` controlled transitions (append-only `complaint_status_history`, `resolved_at` stamped on RESOLVED/CLOSED and cleared when reopened); `POST /complaints/{id}/resolve`; `POST/GET /complaints/{id}/comments` (public notes for any viewer; staff-internal notes restricted to management roles and hidden from regular reporters); `GET /complaints/{id}/status-history`.
- Reporter-visibility rules: students/faculty see only their own complaints; staff/department heads see their department's; ADMIN sees all; PBL Coordinator sees the PBL Management service area.
- Every mutation is audited (`audit_logs`) with actor + old/new values (never credentials); `resolved_at` is captured per request rather than at module import.
- Attachment metadata only (no binaries in PostgreSQL) — the upload flow arrives with the Phase 6 StorageService.
- 180 pytest tests green (121 prior + 59 Phase 5, including the mandated end-to-end workflow test: student creates → staff sees → resolves → reporter sees RESOLVED).

Phase 6 (2026-08-30):

- **Storage abstraction** (`app/providers/storage/`): `StorageService` ABC + `LocalStorage` (files under `STORAGE_DIR`, dev default `uploads/`, git-ignored) + `S3Storage` (boto3, any S3-compatible endpoint — MinIO dev container or AWS S3) + `get_storage_service()` factory reading `STORAGE_PROVIDER`. Provider switch is a configuration change, never a code change.
- `POST /complaints/{id}/attachments` — multipart upload. The `complaint_attachments` table (Phase 2) stores **metadata only**: file name (sanitised basename), media type, provider, server-generated object key, size, and a sha256 hash. Validation before any byte is persisted: extension allowlist (images/PDF/txt/csv), declared media-type match, magic-byte content sniff, size cap (`UPLOAD_MAX_SIZE_BYTES`, default 10 MB). Identical content on the same complaint → `409`.
- `GET /attachments/{id}/download` — the authenticated, RBAC-scoped download route (same object-level visibility as the owning complaint); `Content-Disposition: attachment`. Missing stored file → `404`.
- Security: client filenames never become filesystem paths (UUID object keys), no public URLs, uploads are audited (`COMPLAINT.ATTACHMENT`), credentials for S3/MinIO come from the environment only.
- Dev S3 tests run against a profile-gated MinIO service (`docker compose --profile storage up -d minio`); the S3 test skips when `TEST_S3_ENDPOINT` is not set.
- 206 pytest tests green (180 prior + 26 Phase 6: storage providers incl. real MinIO round-trip, upload/download API, validation + RBAC).

Phase 7 (2026-08-30):

- **Smart Classification** — deterministic, explainable rule-based classifier (`RuleBasedClassifier` in `app/smart/rule_based_classifier.py`, `Classifier` ABC in `app/smart/base.py`). Pipeline: normalize (lowercase, strip punctuation, collapse whitespace) → tokenize → keyword-vote per category → winner = most keyword matches (stable tie-break by YAML order) → issue/location extraction via simple regexes. Keyword rules live in `app/smart/data/categories.yaml`, mapping directly to the seeded category codes — the classifier never invents a category concept.
- Confidence = matched keywords for the winner / total distinct words scanned; 0.0 when no keywords match (→ `category_code = None`).
- Integration in `POST /complaints` is **gap-filling only**: when the reporter explicitly chose a category, the classifier is not consulted for the category (manual choice always wins); when `category_id` is omitted, the classifier fills in the category plus any blank `issue`/`location` fields.
- Preview endpoint `POST /smart/classify` (authenticated, admin/developer-facing) returns category, confidence, matched keywords, issue and location.
- `app/utils/text.py` — simple normalize/tokenize helpers (no NLP libraries).
- 219 pytest tests green (206 prior + 13 Phase 7: WiFi/network, electrical, plumbing, case-insensitive, normalization, ambiguous, no-match, confidence behaviour, issue/location extraction).

Phase 8 (2026-08-30):

- **Priority Engine** — deterministic, explainable rule-based scoring (`PriorityEngine` in `app/smart/priority_engine.py`, `PriorityResult` in `app/smart/base.py`): severity points (LOW 0 · MEDIUM 1 · HIGH 2 · CRITICAL 3) + urgency-keyword bonus (+2; urgent, emergency, fire, flooding, electric shock, …) + category risk (+2 safety-critical HOSTEL/INFRASTRUCTURE/LABORATORY, +1 other known category) + scale bonus (≥10 affected users +1, ≥100 +2).
- Tier mapping: ≤1 LOW · 2–3 MEDIUM · 4–6 HIGH · ≥7 CRITICAL. Every result carries a one-line `explanation` plus a `priority_elements` factor breakdown persisted to the existing JSONB column — no migration.
- Integration in `POST /complaints` is **gap-filling only**: an explicitly provided `priority` always wins (the engine is skipped and `priority_score` stays NULL); otherwise the engine fills `priority` + `priority_score`, reusing the Phase 7 classification's `category_code` when the category was auto-classified (the classifier is never re-run).
- Preview endpoint `POST /smart/priority` (authenticated) returns the priority, score, all four factor scores, matched urgency keywords and the explanation — nothing is persisted.
- 233 pytest tests green (219 prior + 14 Phase 8: LOW/MEDIUM/HIGH/CRITICAL scenarios, factor contributions, case-insensitivity, no-keyword default, thresholds, score-sum invariant, explicit-priority-wins).

Phase 9 (2026-08-30):

- **Routing Engine** (`app/smart/routing_engine.py`) — deterministic category → department mapping built on the DB relationship that already exists: every seeded category carries a `default_department_id`, so a complaint is routed to its category's configured default department; a category-less complaint falls back to the seeded General department (`OTHER`). No ML, no invented departments, pure function of its inputs.
- **Assignment Engine** (`app/smart/assignment_engine.py`) — deterministic staff pick: candidates = active STAFF users of the routed department; winner = lowest number of open (non-terminal) assigned complaints; ties break on the smallest user id. No candidates → clear 409.
- **Assignment service** (`app/services/assignment_service.py`) — the workflow layer between routers and engines: resolves routing from the DB, builds per-staff workloads, validates assignment rules, and records everything. `app/services/audit.py` extracts the shared audit writer (one writer, no router→service duplication).
- `POST /complaints/{complaint_id}/assign` — three modes in one endpoint: AUTO (`assignee_id` omitted → route + least-busy staff), MANUAL (`assignee_id` given, complaint unassigned), REASSIGNED (`assignee_id` given, complaint already assigned). Manual assignment never moves a complaint between departments; AUTO routes it to the category's default department. Management RBAC (ADMIN or same-department STAFF/DEPARTMENT_HEAD).
- `GET /staff/workload` (`app/api/v1/staff.py`) — open complaints per active staff member; DEPARTMENT_HEAD sees only their own department, ADMIN any or all departments.
- Every assignment appends an `assignment_history` row (`assignment_type` AUTO/MANUAL/REASSIGNED, `status` PENDING, notes), a first-time assignment adds a SUBMITTED/CLASSIFIED → ASSIGNED `complaint_status_history` row, and a `COMPLAINT.ASSIGN` audit entry is written.
- 262 pytest tests green (233 prior + 29 Phase 9: routing engine, assignment engine, lowest-workload balance incl. the 3+-open case, deterministic tie-break, PBL complaint → PBL Management, no-staff 409, wrong-department/inactive/non-staff rejections, RBAC matrix, workload endpoint scoping, end-to-end create → assign → resolve).

Phase 10 (2026-08-30):

- **Duplicate Complaint Detection** — deterministic, explainable token-similarity matching (`DuplicateDetector` in `app/smart/duplicate_detector.py`, `DuplicateMatch` in `app/smart/base.py`). Similarity = Jaccard over meaningful word tokens: `|A ∩ B| / |A ∪ B|`, where tokens are the Phase 7 `normalize`/`tokenize` output minus stopwords and single characters (stored in a small `STOPWORDS` set). Threshold is configurable via `DUPLICATE_SIMILARITY_THRESHOLD` (default `0.55`).
- Candidate scoping: only **non-terminal** complaints (RESOLVED/REJECTED/CLOSED excluded), never the complaint itself, and — when the category is known — only complaints of the same category (no invented categories). Winner = highest Jaccard score, ties resolve to the earliest-created complaint (stable). Empty/stopword-only text and an empty complaint table are handled safely (no match, no crash).
- Integration in `POST /complaints` is **informational and never blocks**: on a match the complaint is flagged (`is_duplicate=true`, `master_incident_id=<master>`), a row is written to the existing `duplicate_groups` table (`matched_by=JACCARD`, similarity score), and the `COMPLAINT.CREATE` audit entry records `duplicate_of`. Creation always returns 201.
- Preview endpoint `POST /smart/duplicate` (authenticated) returns `is_duplicate`, `similarity_score`, `matched_complaint_id` and a human-readable `reason` — nothing is persisted.
- 280 pytest tests green (262 prior + 18 Phase 10: jaccard helpers, stopword de-noising, clear duplicate / clearly different, threshold behaviour, same-category scoping, self-exclusion, no-candidates, empty text, terminal-ignored, RBAC, preview endpoint, create integration + audit).

## Quick Start (Local Development)

Prerequisites: Docker Desktop. Copying `.env` is optional (safe defaults are baked into `docker-compose.yml`); it becomes required once real credentials matter (Phases 3+).

```bash
cp .env.example .env          # edit secrets as needed (optional)
docker compose up --build     # one-shot `migrate` service applies migrations, then api/worker start
```

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000/api/v1 (docs at http://localhost:8000/docs)
- PostgreSQL exposed on `localhost:${POSTGRES_PORT:-5432}` for host tooling (pytest, Alembic CLI).
- Seed reference data (roles/departments/categories/SLA rules):
  `docker compose exec api python -m app.db.seed`
- Optional demo users, one per role (LOCAL DEVELOPMENT ONLY — never in
  production): `SEED_DEMO_USERS=true docker compose exec api python -m app.db.seed`
  (password from `SEED_DEMO_PASSWORD`, e.g. `student@smartcampus.edu` / `Demo#12345`).

### Database commands (from `backend/`, URL via `DATABASE_URL`)

```bash
python -m alembic upgrade head                          # apply migrations
python -m alembic downgrade base                        # roll back everything
python -m alembic revision --autogenerate -m "..."      # new revision (later phases)
pytest                                                  # full suite (DB tests need Postgres)
```

See `DATABASE_SCHEMA.md` → "Implementation Status (Phase 2)" for the exact tables, constraints, indexes and naming conventions.

## Documentation Index

| Document                 | Contents                                                       |
| ------------------------ | -------------------------------------------------------------- |
| `ARCHITECTURE.md`        | Full architecture, abstractions, smart engine, cloud topology |
| `DEVELOPMENT_PLAN.md`    | Phase-by-phase plan (1–27), deliverables, acceptance criteria  |
| `DATABASE_SCHEMA.md`     | Tables, relationships, enums, indexes, migrations               |
| `API_DOCUMENTATION.md`   | Endpoint reference + full RBAC matrix (Phases 1–19)             |
| `docker-compose.prod.yml` | Production overlay: loopback-only ports, mandatory secrets       |

## Semester Split

| Semester | Focus                                                                    |
| -------- | ------------------------------------------------------------------------ |
| Semester 1 | Complete functional system, real cloud deployment, health checks/logging, Docker Compose, tests |
| Semester 2 | Cloud-native extension: S3/SQS providers, Kubernetes, HPA, CI/CD, load balancing, HA/DR |

