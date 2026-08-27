# SmartCampus

**SmartCampus: A Cloud-Based Intelligent College Complaint & Issue Management System**

A final-year B.Tech Cloud Computing project. A React + FastAPI + PostgreSQL platform where students, faculty, staff, PBL coordinators, department heads, and admins report, auto-classify, route, assign, track, resolve, and analyze college complaints — powered by an explainable **Smart Engine** and built on a **cloud-provider-independent** architecture.

> **Status:** Phases 1–3 complete (architecture/setup, database + Alembic, authentication + RBAC) as of 2026-08-27.
> Phases are implemented one at a time — see `DEVELOPMENT_PLAN.md` → "Phase Progress Log".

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
- Real cloud deployment in **Semester 1**; Kubernetes, autoscaling, CI/CD in **Semester 2**

## Tech Stack

| Layer        | Technology                                                              |
| ------------ | ----------------------------------------------------------------------- |
| Frontend     | React, Vite, TypeScript, Axios, React Router                             |
| Backend      | Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, Pydantic-Settings  |
| Database     | PostgreSQL 16                                                            |
| Message bus  | Redis (dev + Semester 1); SQS abstraction-ready                          |
| Auth         | JWT access/refresh tokens, bcrypt password hashing, RBAC dependencies    |
| Storage      | `StorageService` → `LocalStorage` / `S3Storage` (metadata in PostgreSQL) |
| Worker       | Separate background process consuming queue events                        |
| Testing      | Pytest + FastAPI `TestClient`; coverage for smart engine & API           |
| Containers   | Docker, Docker Compose                                                    |
| Cloud        | Oracle Cloud Always Free (primary) / Render (easiest) — see `CLOUD_DEPLOYMENT.md` |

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
│       ├── api/v1/                 # routers (health/live now; more per phase)
│       ├── worker/worker.py        # worker process skeleton (heartbeat)
│       └── tests/                  # pytest suite (health, config, database)
└── frontend/                       # React + Vite + TypeScript
    ├── Dockerfile · nginx/default.conf · package.json · tsconfig.json · vite.config.ts
    └── src/                        # App.tsx, main.tsx, index.css (Phase 1 placeholder)
```

Planned-but-not-yet-created (phase-gated):
`docker-compose.prod.yml` + `deploy/` (Phases 16-17),
`CLOUD_DEPLOYMENT.md` (Phase 17).

## Current Status — Phase 3 complete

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
- The **API container runs `alembic upgrade head` on startup**, so a clean clone is migrated automatically.
- Idempotent **seed framework** (`python -m app.db.seed`): 6 roles, 13 departments, 13 categories, 4 SLA rules.
- Database tests added (`tests/test_db_migrations.py`, `tests/test_db_models.py`, `tests/test_db_seed.py`): schema after migration, migration round-trip, relationships, FK/uniqueness/CHECK enforcement, trigger, seed idempotency — they auto-skip when no PostgreSQL is reachable.

Phase 3 (2026-08-27):

- **Authentication + RBAC** on the Phase 2 schema — no migration required (the `refresh_tokens` table and `users.last_login_at` already exist).
- `POST /auth/register` (self-service STUDENT/FACULTY only; duplicate → 409; privileged roles refused), `POST /auth/login` (generic 401 — no account enumeration; 403 for deactivated accounts), `POST /auth/refresh` (rotating opaque tokens stored as SHA-256 digests), `POST /auth/logout` (presented-token or all-sessions revocation, ownership-scoped), `GET /auth/me`.
- JWT access tokens (HS256, `sub`/`type`/`iat`/`exp`/`jti`), secret + lifetimes from environment; bcrypt (cost 12) password hashing; deactivated users are rejected at login **and** on every authenticated request.
- Reusable dependency factories: `get_current_user`, `get_optional_current_user`, `require_roles(...)`, `require_admin` — every future route composes these.
- `API_DOCUMENTATION.md` created (endpoint reference + RBAC matrix); frontend auth foundation added (login/registration forms, session state, fetch client with transparent token refresh).

## Quick Start (Local Development)

Prerequisites: Docker Desktop. Copying `.env` is optional (safe defaults are baked into `docker-compose.yml`); it becomes required once real credentials matter (Phases 3+).

```bash
cp .env.example .env          # edit secrets as needed (optional)
docker compose up --build     # api runs `alembic upgrade head` before serving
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
| `API_DOCUMENTATION.md`   | Endpoint reference, RBAC matrix (auth + health; extended per phase) |
| `CLOUD_DEPLOYMENT.md`    | Provider guides: Oracle Cloud, Render, AWS (created Phase 17)   |

## Semester Split

| Semester | Focus                                                                    |
| -------- | ------------------------------------------------------------------------ |
| Semester 1 | Complete functional system, real cloud deployment, health checks/logging, Docker Compose, tests |
| Semester 2 | Cloud-native extension: S3/SQS providers, Kubernetes, HPA, CI/CD, load balancing, HA/DR |

