# SmartCampus

**SmartCampus: A Cloud-Based Intelligent College Complaint & Issue Management System**

A final-year B.Tech Cloud Computing project. A React + FastAPI + PostgreSQL platform where students, faculty, staff, PBL coordinators, department heads, and admins report, auto-classify, route, assign, track, resolve, and analyze college complaints — powered by an explainable **Smart Engine** and built on a **cloud-provider-independent** architecture.

> **Status:** Phase 1 (architecture + repository setup) **complete** as of 2026-08-23.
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
│   ├── Dockerfile · requirements.txt · pytest.ini
│   └── app/
│       ├── main.py                 # app factory, CORS, single /api/v1 router
│       ├── core/config.py          # env-driven settings (pydantic-settings)
│       ├── api/v1/                 # routers (health/live now; more per phase)
│       ├── worker/worker.py        # worker process skeleton (heartbeat)
│       └── tests/                  # pytest suite (health + config)
└── frontend/                       # React + Vite + TypeScript
    ├── Dockerfile · nginx/default.conf · package.json · tsconfig.json · vite.config.ts
    └── src/                        # App.tsx, main.tsx, index.css (Phase 1 placeholder)
```

Planned-but-not-yet-created (phase-gated): `backend/alembic/` (Phase 2),
`API_DOCUMENTATION.md` (Phase 3+), `docker-compose.prod.yml` + `deploy/` (Phases 16-17),
`CLOUD_DEPLOYMENT.md` (Phase 17).

## Current Status — Phase 1 complete

Delivered (2026-08-23):

- FastAPI backend skeleton + **separate worker process skeleton** (two-process container layout).
- `GET /api/v1/health/live` → `200 {"status":"ok","service":"smartcampus-api","version":"0.1.0","environment":"development"}`.
- Environment-driven `Settings` (`backend/app/core/config.py`) — provider choices via environment variables, no cloud SDKs, nothing hardcoded.
- React (Vite + TypeScript) frontend skeleton that renders the project title and polls the API health endpoint.
- Dockerfiles (backend, frontend) and a `docker-compose.yml` skeleton: `api`, `worker`, `db` (postgres:16), `redis` (redis:7), `frontend` (nginx). No application code touches `db`/`redis` yet by design (Phases 2 and 12).
- Verified: 6 pytest tests pass (Python 3.14, venv), `tsc && vite build` passes, live uvicorn HTTP smoke test passed. `docker compose` execution was not possible on this machine because the Docker engine daemon was not running; the compose file itself was validated with `docker compose config`.

## Quick Start (Local Development)

Prerequisites: Docker Desktop. Copying `.env` is optional in Phase 1 (safe defaults are baked into `docker-compose.yml`); it becomes required once real credentials matter (Phases 3+).

```bash
cp .env.example .env          # edit secrets as needed (optional in Phase 1)
docker compose up --build
```

- Frontend: http://localhost:5173
- Backend API: http://localhost:8000/api/v1 (docs at http://localhost:8000/docs)
- Seed data creates default admin / roles / departments / categories / SLA rules.

## Documentation Index

| Document                 | Contents                                                       |
| ------------------------ | -------------------------------------------------------------- |
| `ARCHITECTURE.md`        | Full architecture, abstractions, smart engine, cloud topology |
| `DEVELOPMENT_PLAN.md`    | Phase-by-phase plan (1–27), deliverables, acceptance criteria  |
| `DATABASE_SCHEMA.md`     | Tables, relationships, enums, indexes, migrations               |
| `API_DOCUMENTATION.md`   | Endpoint reference, RBAC matrix (created from Phase 3)          |
| `CLOUD_DEPLOYMENT.md`    | Provider guides: Oracle Cloud, Render, AWS (created Phase 17)   |

## Semester Split

| Semester | Focus                                                                    |
| -------- | ------------------------------------------------------------------------ |
| Semester 1 | Complete functional system, real cloud deployment, health checks/logging, Docker Compose, tests |
| Semester 2 | Cloud-native extension: S3/SQS providers, Kubernetes, HPA, CI/CD, load balancing, HA/DR |

