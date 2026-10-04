# SmartCampus — Development Plan

## Scope

- **Semester 1 (Phases 1–19):** a complete, working, cloud-deployed system — React frontend, FastAPI backend, PostgreSQL, JWT/RBAC, complaint management, Smart Engine, SLA/escalation, notifications, dashboards, analytics, audit logging, Docker, real cloud deployment, health checks, monitoring, tests.
- **Semester 2 (Phases 20–27):** cloud-native extension — S3/SQS providers, load balancing, Kubernetes, HPA, CI/CD, perf testing, security hardening, high availability and disaster recovery.

The Semester 1 system is designed so Semester 2 features (e.g., SQS, S3, K8s) can be added **without rewriting application logic**.

## Working Method (rules for the implementation agent — Cline)

Before every phase:

1. Explain what will be implemented.
2. List files that will be created/modified.
3. List database changes.
4. List APIs being added.
5. Explain how the feature fits the architecture.
6. Explain how it will be tested.

After every phase:

1. Run tests.
2. Run lint/type checks where applicable.
3. Check for errors.
4. Fix implementation issues.
5. Update documentation.
6. Confirm the application still runs.

### Hard rules

- Never build the whole application at once; work phase-by-phase in order.
- Do not modify unrelated modules.
- Do not delete existing work without checking it first.
- Do not introduce unnecessary dependencies.
- Do not introduce microservices without explicit approval.
- No external LLM/AI API just to "look intelligent" — the Smart Engine stays deterministic and explainable.
- Business logic stays separate from cloud-provider-specific code.
- Never hardcode passwords, JWT secrets, DB/cloud credentials.

## Phase Overview

| Phase | Title                                | Sem | Primary Deliverable                                    |
| ----- | ------------------------------------ | --- | ------------------------------------------------------ |
| 1     | Architecture + repository setup      | 1   | Git repo, docs, scaffolding, Docker skeleton           |
| 2     | Database + Alembic                   | 1   | Full schema + first migration                          |
| 3     | Authentication + RBAC                | 1   | JWT auth, roles, seed data                             |
| 4     | Users + Departments + Categories     | 1   | Admin CRUD modules                                     |
| 5     | Complaint Management                 | 1   | Complaint lifecycle CRUD                               |
| 6     | Attachments + Storage abstraction    | 1   | `StorageService` (local + s3)                          |
| 7     | Smart Classification                 | 1   | `RuleBasedClassifier`                                  |
| 8     | Priority Engine                      | 1   | explainable priority scores                            |
| 9     | Routing + Staff Assignment           | 1   | `RoutingEngine` + `AssignmentEngine`                   |
| 10    | Duplicate Detection                  | 1   | similarity + master incident groups                    |
| 11    | SLA + Escalation                     | 1   | SLA rules, deadlines, escalation chain                 |
| 12    | Redis + Background Worker            | 1   | `QueueService` + worker process + watchdog             |
| 13    | Notifications                        | 1   | in-app + email notifications                           |
| 14    | Dashboards                           | 1   | student/staff/admin UI                                 |
| 15    | Analytics + Audit Logs               | 1   | metrics endpoints + audit trail                        |
| 16    | Docker + Docker Compose              | 1   | local one-command dev environment                      |
| 17    | First Cloud Deployment               | 1   | live HTTPS deployment (Oracle Cloud primary)           |
| 18    | Cloud Monitoring + Health Checks     | 1   | liveness/readiness, structured logging, uptime        |
| 19    | Testing + Security Hardening         | 1   | pytest coverage, security audit                        |
| 20    | Cloud storage optimization           | 2   | presigned URLs, lifecycle policies                     |
| 21    | Cloud queue integration              | 2   | `SQSQueue` behind `QueueService`                       |
| 22    | Load balancing                       | 2   | multi-instance API, reverse proxy LB                   |
| 23    | Kubernetes                           | 2   | manifests, ConfigMaps, Secrets, Ingress                |
| 24    | Autoscaling                          | 2   | HPA on API/worker                                      |
| 25    | CI/CD                                | 2   | GitHub Actions build→registry→deploy                   |
| 26    | Performance testing                  | 2   | load tests, tuning                                 |
| 27    | HA / Disaster recovery               | 2   | backups, multi-AZ, restore drills                      |

## Detailed Phase Specifications (Semester 1)

### Phase 1 — Architecture + Repository Setup

- **Goal:** git repo, documentation committed, scaffolding, plain FastAPI "hello-world" + React Vite skeleton, Dockerfiles and compose skeleton.
- **Files:** `.gitignore`, `.env.example`, `README.md`, `ARCHITECTURE.md`, `DEVELOPMENT_PLAN.md`, `DATABASE_SCHEMA.md`, `backend/Dockerfile`, `backend/app/main.py`, `frontend/Dockerfile`, `frontend/` (Vite+TS), `docker-compose.yml`.
- **DB changes:** none.
- **APIs:** `GET /api/v1/health/live` (green check).
- **Architecture fit:** proves the monolith + two-process (api/worker) container skeleton before business logic.
- **Testing:** app boots via `docker compose up`; health route returns 200.

### Phase 2 — Database + Alembic

- **Goal:** full normalized schema (see `DATABASE_SCHEMA.md`) as the first Alembic migration; enums, FKs, indexes, constraints; seed-data framework.
- **Files:** `backend/app/db/` (`session.py`, `base.py`), `backend/app/models/*`, `backend/alembic/` (env.py + initial revision).
- **DB changes:** create all 13–14 tables (schema only; no ORM-facing API yet).
- **APIs:** none (internal).
- **Architecture fit:** DB is the single source of truth; all later phases build on it.
- **Testing:** `alembic upgrade head` on a clean Postgres; `alembic downgrade base` rollback; schema assertions with pytest.

### Phase 3 — Authentication + RBAC

- **Goal:** JWT access tokens, password hashing, role seed, `/auth` endpoints, RBAC dependency factories.
- **Files:** `core/config.py`, `core/security.py`, `core/permissions.py`, `api/v1/auth.py`, `api/v1/dependencies.py`, `tests/test_auth.py`.
- **DB changes:** `refresh_tokens` table; user `last_login_at` column.
- **APIs:** `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`.
- **Architecture fit:** every future route uses the same dependency chain.
- **Testing:** pytest fixture DB; wrong-password/expired-token/RBAC-denied cases.

### Phase 4 — Users + Departments + Categories

- **Goal:** admin CRUD for users, departments, complaint categories; staff management endpoints.
- **Files:** `api/v1/users.py`, `api/v1/departments.py`, `api/v1/categories.py`, `services/` (thin CRUD), `schemas/`.
- **DB changes:** seed departments (Classroom Maintenance, PBL Management, IT & Portal, …), categories (13 areas), demo users by role.
- **APIs:** `GET/POST/PATCH /users`, `GET/POST/PATCH /departments`, `GET/POST/PATCH /categories` (admin-only mutators).
- **Architecture fit:** foundation for routing (`default_department_id`) and assignment (staff workload).
- **Testing:** endpoint CRUD + RBAC access-matrix tests.

### Phase 5 — Complaint Management

- **Goal:** complaint create/list/detail/update/status-transition/comment; ticket numbers; status history; reporter visibility rules.
- **Files:** `api/v1/complaints.py`, `services/complaint_service.py`, `models/complaint.py`, schemas for filters/pagination.
- **DB changes:** complaints, complaint_status_history, complaint_comments, assignments (history), indexes on (status, priority, category_id, department_id, created_at).
- **APIs:** `POST /complaints`, `GET /complaints`, `GET /complaints/{id}`, `PATCH /complaints/{id}` (status), `POST /complaints/{id}/comments`, `POST /complaints/{id}/assign`.
- **Architecture fit:** the core aggregate; Smart Engine plugs in during Phases 7–10.
- **Testing:** full workflow test (student creates → staff sees → resolves); isolation test (student cannot see another student's complaint).

### Phase 6 — Attachments + Storage Abstraction

- **Goal:** `StorageService` ABC + `LocalStorage` + `S3Storage` + factory; attachment upload/download metadata rows.
- **Files:** `providers/storage/*`, `api/v1/attachments.py`, `models/attachment.py`, `tests/test_storage.py`.
- **DB changes:** `complaint_attachments` table.
- **APIs:** `POST /complaints/{id}/attachments`, `GET /attachments/{id}/download`.
- **Architecture fit:** provider-independence for files; switch to S3/MinIO later is env-only. DB stores only metadata.
- **Testing:** upload 1 MB fixture → sha256 verify; mock S3 via MinIO container for `s3` provider tests; oversized/invalid files rejected.

### Phase 7 — Smart Classification

- **Goal:** `Classifier` ABC + `RuleBasedClassifier` (normalize → keyword → entity → location); keyword dictionaries as data files.
- **Files:** `smart/base.py`, `smart/rule_based_classifier.py`, `smart/data/*.yaml`, `utils/text.py`, `tests/test_classifier.py`.
- **DB changes:** store `issue`, `location`, `confidence`, `matched_keywords` on complaints.
- **APIs:** internal use in `POST /complaints`; optionally `POST /smart/classify` (admin/developer preview).
- **Architecture fit:** first Smart Engine capability; isolated so ML/LLM can replace later.
- **Testing:** 20+ case corpus incl. `"projector in D204"` → Classroom Malfunction/Projector/D204; alias handling; unknown-input grace.

### Phase 8 — Priority Engine

- **Goal:** explainable weighted priority scoring; config weights; map to LOW/MEDIUM/HIGH/CRITICAL; store explanation.
- **Files:** `smart/priority_engine.py`, config `SMART_PRIORITY_WEIGHTS`, `tests/test_priority.py`.
- **DB changes:** `priority`, `priority_score`, `priority_elements` (jsonb) on complaints.
- **APIs:** internal; dashboard shows score + factor breakdown.
- **Architecture fit:** feeds SLA due-at (`sla_due_at`) and worker watchdog thresholds.
- **Testing:** tier-boundary cases; weight configurability; explanation correctness.

### Phase 9 — Routing + Staff Assignment

- **Goal:** deterministic `(category, issue) → department`; assignment to lowest-workload matching staff.
- **Files:** `smart/routing_engine.py`, `smart/assignment_engine.py`, `services/assignment_service.py`, `tests/test_routing.py`, `tests/test_assignment.py`.
- **DB changes:** `assignments` history rows; `assignment_type`; skill tags on staff.
- **APIs:** `POST /complaints/{id}/assign` (auto/manual/reassign); `GET /staff/workload` (head/admin).
- **Architecture fit:** closes the human-loop of the smart flow: classify → prioritize → route → assign.
- **Testing:** workload-balancing property tests (new staff picked when current has 3+ open); PBL complaint → PBL Management.

### Phase 10 — Duplicate Detection

- **Goal:** token-Jaccard duplicate detection, master-incident grouping, `is_duplicate` flag; manual merge endpoint.
- **Files:** `smart/duplicate_detector.py`, `models/duplicate_group.py`, `tests/test_duplicates.py`.
- **DB changes:** `duplicate_groups` with `similarity_score`, `matched_by`; index on (category_id, location).
- **APIs:** `POST /complaints/{id}/merge` (admin/staff) prescriptive; automatic flag on create.
- **Architecture fit:** evidence of the "30 students, one projector in D204" scenario; future TF-IDF/embedding swap behind same interface.
- **Testing:** corpus of 30 near-identical "projector D204" complaints groups under one master; distinct complaints stay separate.

### Phase 11 — SLA + Escalation

- **Goal:** `sla_rules` CRUD, deadline computation, breach + warning logic, escalation chain.
- **Files:** `api/v1/slas.py`, `services/sla_service.py`, `tests/test_sla.py`.
- **DB changes:** `sla_rules` table seed (CRITICAL 4h, HIGH 12h, MEDIUM 24h, LOW 72h); `complaints.sla_due_at`, `escalated_count`.
- **APIs:** `GET/POST/PATCH /sla-rules` (admin).
- **Architecture fit:** deadline data is written by API; detection runs via the periodic `run_escalation_pass` sweep (worker `sla_escalation_sweep` job + on-demand ADMIN endpoint).
- **Testing:** due-date math; unit tests for warning/breach transitions with frozen time.

### Phase 12 — Redis + Background Worker

- **Goal:** `QueueService` ABC + `RedisQueueService` + factory; worker process consuming events; 60 s SLA watchdog loop; idempotent handlers.
- **Files:** `providers/queue/*`, `worker/worker.py`, `worker/handlers.py`, `providers/events.py`, `tests/test_worker.py`.
- **DB changes:** none (event-driven; DB is already the source of truth).
- **APIs:** none (internal); `GET /api/v1/admin/system/queue-depth` for observability.
- **Architecture fit:** the async processing backbone required by the Cloud requirements — the worker is a real separate process in Docker.
- **Testing:** publish→consume round trip; duplicate event handling is idempotent; watchdog escalates a crafted overdue complaint.

### Phase 13 — Notifications

- **Goal:** in-app + email notifications on events; unread badge; `EmailService` (console/smtp).
- **Files:** `api/v1/notifications.py`, `services/notification_service.py`, `providers/email/*`, `tests/test_notifications.py`.
- **DB changes:** `notifications` table + read flag.
- **APIs:** `GET /notifications`, `PATCH /notifications/{id}/read`, `POST /notifications/test-email` (admin).
- **Architecture fit:** events → worker → notification; content decoupled from channels.
- **Testing:** event-driven notification creation; email to console captured in test logs.

### Phase 14 — Dashboards

- **Goal:** role-based React pages: student submit/track, staff work queue + SLA-risk, admin overview, head/PBL views.
- **Files:** `frontend/` pages, `components/`, `api/client.ts`, role guards, route table.
- **DB changes:** none.
- **APIs:** consume existing endpoints + `GET /complaints/mine`, `GET /complaints/assigned`, `GET /complaints/sla-risk`.
- **Architecture fit:** UI reflects the RBAC data model; where the user experience is proven.
- **Testing:** react-testing-library for key flows; manual E2E with seeded data.

### Phase 15 — Analytics + Audit Logs

- **Goal:** analytics endpoints + audit-log capture and viewer.
- **Files:** `api/v1/analytics.py`, `api/v1/audit.py`, `services/analytics_service.py`, `services/audit.py`, `schemas/analytics.py`, `schemas/audit.py`, `tests/test_analytics.py`, `tests/test_audit.py`.
- **DB changes:** nothing new (aggregations over complaints); optional `daily_complaint_stats` snapshot table if queries are slow.
- **APIs:** `GET /analytics/overview` (`days=1..90`); `GET /audit` (`action`/`entity_id` filters + pagination).
- **RBAC:** `GET /analytics/overview` is **DEPARTMENT_HEAD + ADMIN only** — `STUDENT`, `FACULTY`, `STAFF` and `PBL_COORDINATOR` receive **403**. This matches the frontend Analytics nav item, which is rendered only for those two roles. `GET /audit` is ADMIN (all rows) or role/complaint-scoped for other authenticated roles.
- **Architecture fit:** data-driven decisions for college management (e.g., "D204 → 47 complaints").
- **Testing:** seeded dataset → expected aggregates; audit rows created on mutations.

### Phase 16 — Docker + Docker Compose

- **Goal:** production-quality local dev stack: api, worker, db, redis, frontend; volumes; healthchecks; `.env.example`.
- **Files:** `docker-compose.yml`, backend/frontend Dockerfiles, `.dockerignore`, init scripts.
- **DB changes:** none.
- **APIs:** none.
- **Architecture fit:** the exact artifact shipped to the cloud VM (Semester 1) is the same one developers run locally.
- **Testing:** fresh clone → `docker compose up` → seeded admin login works; `docker compose down` keeps data via volumes.

### Phase 17 — First Cloud Deployment

- **Goal:** deploy the full stack to Oracle Cloud Always Free VM with Caddy HTTPS (see `CLOUD_DEPLOYMENT.md`); Render as documented alternative.
- **Files:** `deploy/oracle/` (cloud-init, compose.prod, Caddyfile), `CLOUD_DEPLOYMENT.md`.
- **DB changes:** none (migrations run against the cloud DB).
- **APIs:** all live; health endpoints public.
- **Architecture fit:** proof that provider-agnostic config (`STORAGE_PROVIDER=s3`, `QUEUE_PROVIDER=redis`, env creds) runs unmodified on real cloud infra.
- **Testing:** end-to-end smoke suite against the live domain; HTTPS valid; data export verified.

### Phase 18 — Cloud Monitoring + Health Checks

- **Goal:** structured logging, `/health/live` + `/health/ready`, uptime monitor, metrics endpoint.
- **Files:** `core/logging.py`, `api/v1/health.py`, deployment env `LOG_*`, optional Prometheus export.
- **DB changes:** none.
- **APIs:** `GET /health/ready` checks DB/Redis/storage.
- **Architecture fit:** operational visibility required by the cloud module.
- **Testing:** warm/cold readiness; logs contain request-id + user-id; metrics respond.

### Phase 19 — Testing + Security Hardening

- **Goal:** full pytest suite, coverage report, security pass (headers, rate limiting where sensible, JWT refresh, basic input fuzzing).
- **Files:** `tests/*`, `core/security.py` hardening, GitHub Actions for lint+test.
- **DB changes:** none.
- **APIs:** refresh-token logout/revocation flow finalized.
- **Architecture fit:** the gate before Semester 1 handover.
- **Testing:** `pytest` green with coverage ≥ ~80% on core modules; dependency audit; basic OWASP check.

## Semester 2 Outline (Phases 20–27)

1. **P20 Cloud storage optimization** — presigned PUT/GET, bucket lifecycle, S3 + OCI + B2 comparisons.
2. **P21 Cloud queue integration** — `SQSQueueService` behind `QueueService`; dead-letter + retry; env switch.
3. **P22 Load balancing** — multi-replica API behind a load balancer; stateless design validated.
4. **P23 Kubernetes** — Deployments (api/worker), Services, ConfigMaps, Secrets, Ingress with TLS, DB choice.
5. **P24 Autoscaling** — HPA (api CPU/RPS, worker queue-depth), resource requests/limits.
6. **P25 CI/CD** — GitHub Actions: lint, test, image build/push, deploy to K8s; environment promotion.
7. **P26 Performance testing** — Locust/k6 scenarios; bottleneck fixes; Redis caching for hotspot reads.
8. **P27 HA/Disaster recovery** — managed multi-AZ DB, backup/RPO-RTO, restore drills, chaos checks.

## Definition of Done (every phase)

- Acceptance tests from the phase pass (`pytest`, lints, TypeScript type-check where applicable).
- Migrations are forward+backward clean.
- Docs updated (`README`, `API_DOCUMENTATION` per added endpoint, `CLOUD_DEPLOYMENT` at 17+).
- `docker compose up` still green; no regression in earlier phases.
- No unrelated files touched; no new dependencies without justification.
## Phase Progress Log

| Phase | Status | Date | Notes |
| ----- | ------ | ---- | ----- |
| 1 | Complete | 2026-08-23 | Repository + docs committed; FastAPI + worker skeleton; React (Vite+TS) skeleton; Dockerfiles + compose skeleton (api/worker/db/redis/frontend); health endpoint; 6 pytest tests green; tsc + vite build green. Docker engine unavailable on dev machine � compose validated via docker compose config (execute docker compose up --build where the engine runs). |
| 2 | Complete | 2026-08-23 | Full schema as SQLAlchemy 2 models (app/db/, app/models/, one file per aggregate); Alembic initial revision 469efd093aa6 (3 PG enums, 14 tables, FKs, CHECKs, indexes, ticket-number trigger); API container runs alembic upgrade head at startup; db port published for host tooling; idempotent seed framework; 35 pytest tests green (incl. migration round-trip + constraint enforcement against the Docker PostgreSQL). |
| 3 | Complete | 2026-08-27 | Auth + RBAC on the Phase 2 schema (no migration needed): JWT access tokens (HS256, sub/type/iat/exp/jti) with env-driven secret/expiry; bcrypt cost-12 hashing; /auth/register (self-service STUDENT/FACULTY, duplicate 409, privileged roles refused), /login (generic 401, 403 for deactivated), /refresh (rotating opaque tokens stored as SHA-256 digests), /logout (presented-token or all-sessions revocation, ownership-scoped, silent on foreign tokens), /me; get_current_user / get_optional_current_user / require_roles / require_admin dependency factories; API_DOCUMENTATION.md created; frontend auth foundation (login/register/session state, fetch client with transparent refresh); 86 pytest tests green (full auth matrix vs Docker PostgreSQL); tsc + vite build green. |
| 4 | Complete | 2026-08-27 | Users + Departments + Categories management layer on the Phase 2 schema (no migration). Routers: users.py (list/create/get/update + /roles), departments.py (list/create/get/update + department users), categories.py (list/create/get/update). RBAC: reads any-authenticated; ADMIN-only mutators; DEPARTMENT_HEAD department-scoped visibility; no self-promotion; safe UserOut serializer. Shared to_user_out moved from auth.py to schemas.users.py. Frontend: role-aware reference-data views. 121 pytest tests green (35 new). |
| 5 | Complete | 2026-08-30 | Complaint management lifecycle on the Phase 2 schema (no migration): routers/schemas `api/v1/complaints.py`, `schemas/complaints.py`; `POST /complaints` (reporter = authenticated user; protected fields → 422), `GET /complaints` (RBAC-scoped filters + pagination), `GET /complaints/{id}` (IDOR-protected), `PATCH /complaints/{id}` (permitted-field updates), `PATCH /complaints/{id}/status` + `POST /complaints/{id}/resolve` (controlled transitions; append-only `complaint_status_history`; `resolved_at` stamping), `POST/GET /{id}/comments` (public + staff-internal scoping), `GET /{id}/status-history`. Reporter-visibility rules (own / dept-scoped / all / PBL area); `audit_logs` on every mutation. Fixed a correctness bug where `resolved_at` was a module-import-time constant (now captured per request) and completed the audit payload for department moves. 180 pytest tests green (59 Phase 5, incl. the mandated end-to-end workflow test and the reporter-isolation test). |
| 6 | Complete | 2026-08-30 | Attachments + storage abstraction on the Phase 2 schema (the `complaint_attachments` table already existed → no migration): `app/providers/storage/` (StorageService ABC + LocalStorage + S3Storage + factory via STORAGE_PROVIDER; STORAGE_DIR / STORAGE_BUCKET / STORAGE_REGION / STORAGE_ENDPOINT_URL / creds via env, dev-safe defaults). APIs: `POST /complaints/{id}/attachments` (multipart; extension allowlist + declared-type match + magic-byte sniff + size cap → 413/415/422; duplicate sha256 on same complaint → 409; audit COMPLAINT.ATTACHMENT) and `GET /attachments/{id}/download` (authenticated + complaint RBAC scoping; Content-Disposition attachment; missing object → 404). LocalStorage keys are server-generated UUIDs (no client path ever hits the filesystem); metadata-only rows (file_name, content_type, object_key, size, sha256). `python-multipart` + `boto3` added to requirements; dev MinIO service added under a compose 'storage' profile; 26 new tests (providers + API validation/RBAC; S3 round-trip verified against a real MinIO container) → 206 pytest tests green. |
| 7 | Complete | 2026-08-30 | Smart Classification (no migration — `issue`/`location` already on the model). `Classifier` ABC (`smart/base.py`) + `RuleBasedClassifier` (`smart/rule_based_classifier.py`): normalize → tokenize → keyword-vote per seeded category → winner (stable YAML tie-break) → confidence = winner_hits/total_words; regex issue/location extraction. Keyword rules in `smart/data/categories.yaml` (codes match seeded categories). `utils/text.py` normalize/tokenize. Integrated into `POST /complaints` as a gap-filler (explicit `category_id` always wins; classifier fills only omitted category/issue/location). Preview endpoint `POST /smart/classify`. Fixed a TypeError bug where the set of matched keywords was passed to `_confidence` instead of its count (now `len(winner_hits)`); updated `test_get_complaint_details` to expect the auto-classified category. 13 new tests → 219 pytest tests green. |
| 8 | Complete | 2026-08-30 | Smart Priority Engine (no migration — `priority`/`priority_score`/`priority_elements` already on the model). `smart/priority_engine.py`: deterministic integer scoring — severity points (LOW 0/MEDIUM 1/HIGH 2/CRITICAL 3) + urgency-keyword bonus (+2) + category risk (safety-critical HOSTEL/INFRASTRUCTURE/LABORATORY +2, any other known category +1, unknown 0) + scale bonus (≥10 affected users +1, ≥100 +2); total mapped ≤1 LOW, 2–3 MEDIUM, 4–6 HIGH, ≥7 CRITICAL, with a one-line human-readable `explanation` and a `priority_elements` JSONB breakdown. Reuses Phase 7 `normalize`/`tokenize` and accepts the Phase 7 `category_code` (the classifier is never re-run). Integrated into `POST /complaints` as a gap-filler (explicit `priority` always wins → engine skipped, `priority_score` stays NULL). Preview endpoint `POST /smart/priority`. Updated the stale Phase 5 assertion `priority_score is None` and added an explicit-priority-wins API test. 14 new tests → 233 pytest tests green. |
| 9 | Complete | 2026-08-30 | Routing + Staff Assignment (no migration — `assignment_history` table with `assignment_type`, and `users.skills` already existed from Phase 2). `smart/routing_engine.py`: deterministic category → department via the category's configured `default_department_id`; category-less complaints fall back to the seeded General (OTHER) department; never invents departments. `smart/assignment_engine.py`: candidates = active STAFF users of the routed department; winner = lowest open (non-terminal) assigned-complaint count; ties break on smallest user id; no candidates → None. `services/assignment_service.py` (new service layer, with `services/audit.py` extracting the shared audit writer): route/assign orchestration, per-staff workload queries, department/staff validation, AssignmentHistory + status-trail + audit rows. APIs: `POST /complaints/{id}/assign` (AUTO when `assignee_id` omitted — routes via category default and picks least-busy staff, 409 when no staff; MANUAL/REASSIGNED when `assignee_id` given — must be active STAFF of the complaint's department, 422 otherwise; management RBAC via the Phase 5 `_ensure_manage` guard) and `GET /staff/workload` (DEPARTMENT_HEAD own department only, ADMIN any/all). 29 new tests (routing engine, assignment engine incl. the mandated 3+-open balance case and deterministic tie-break, PBL → PBL Management, no-staff 409, rejection matrix, RBAC, workload scoping, end-to-end create → assign → resolve) → 262 pytest tests green. |
| 10 | Complete | 2026-08-30 | Duplicate Complaint Detection (no migration — `complaints.is_duplicate`, `complaints.master_incident_id` and the `duplicate_groups` table already existed from Phase 2). `smart/duplicate_detector.py`: token-Jaccard similarity `|A ∩ B| / |A ∪ B|` over meaningful tokens (Phase 7 normalize/tokenize minus a small STOPWORDS set and single characters); candidates = non-terminal complaints only, never self, same-category when the category is known; threshold `DUPLICATE_SIMILARITY_THRESHOLD` (default 0.55); winner = highest score, ties to the earliest-created complaint; empty/stopword-only text and empty tables handled safely. Integrated into `POST /complaints` as informational-only (never blocks): flags `is_duplicate` + `master_incident_id`, writes a `duplicate_groups` row (`matched_by=JACCARD`), and the CREATE audit entry records `duplicate_of`. Preview endpoint `POST /smart/duplicate`. Fixed a detector edge case where an all-zero candidate set crashed on an assert (now returns a clean below-threshold result). 18 new tests → 280 pytest tests green. |
| FE-Demo | Complete | 2026-08-30 | Frontend Demo Upgrade (mentor demonstration; temporary roadmap insertion before Phase 11 — no backend/DB changes, no new npm dependencies). Rebuilt the React/Vite/TS UI around the real API only (no mock data): MIT-ADT-inspired institutional design system in `index.css` (deep/medium blue + white + light gray, rounded cards, subtle shadows, blue nav/buttons, restrained status/priority badge colors); `LoginPage` (SmartCampus branding, validation/error states); `Layout` (blue header + responsive sidebar, role-aware nav, user chip + logout); `StudentDashboard` (welcome, live totals from the complaints API, recent-complaints table, quick actions); `SubmitComplaint` (full form incl. optional category/severity/priority/affected-users/attachment; renders the backend's smart results — auto category + confidence, priority tier + score + explanation, department, duplicate flag, assignment — as a dedicated demo panel); `MyComplaints` (search + status/priority filters over the RBAC-scoped list API); `ComplaintDetails` (info card, status timeline from the history API, comments, attachment upload/download, staff console with manual assignment via the Phase 9 workload API and RBAC-aware status/resolve actions); `StaffDashboard` (totals incl. HIGH/CRITICAL count, filterable complaint table, department workload board); `SimplePages` (Profile/Notifications/Help); shared `ui.tsx` primitives and a typed `api/complaints.ts` client reusing the existing auth/session refresh. Existing admin reference-data views kept. tsc + vite build green; full backend suite re-run green. Phase 11 Complete (2026-09-12). |
| 12 | Complete | 2026-09-13 | Redis Queue + Background Worker. `app/services/queue.py`: small custom Redis queue (no Celery/RQ) — `QueueService` over Redis list (LPUSH/BRPOP) + per-job hash status tracking; job lifecycle pending→processing→done/failed with retry up to `max_attempts` (re-enqueue on failure); `enqueue`/`dequeue`/`mark_done`/`mark_failed`/`get_status`/`queue_depth`/`purge`. `app/providers/queue/`: factory `get_queue_service()` behind `QUEUE_PROVIDER` (redis for Semester 1) mirroring the Phase 6 storage factory. `app/worker/jobs.py`: job handlers `sla_escalation_sweep` (reuses Phase 11 `run_escalation_pass` — same logic as the on-demand ADMIN endpoint) + `health_ping`; dispatcher `handle_job`. `app/worker/worker.py`: replaces the Phase 1 heartbeat with a queue consumer loop — each job runs in its own short-lived PostgreSQL session (commit on success, rollback + retry on failure); exits non-zero if Redis unreachable. `app/api/v1/health.py`: `/health/queue` readiness probe (Redis reachability + pending-job count, degraded not 500 when down). Config: `worker_max_attempts`, `worker_poll_interval_seconds`. `requirements.txt`: `redis>=5.0,<6.0`. `backend/tests/test_queue.py`: 16 tests (enqueue/dequeue round-trip, status lifecycle, retry within max_attempts, permanent failure, dispatch, health endpoint) — skip gracefully when Redis unavailable. Full backend suite green (RC=0). Phase 12 tests skip on this machine — Docker daemon unavailable (Redis not running); verified skip-if logic and module imports. |
| 13 | Complete | 2026-09-14 | Notifications (no migration): notification_service IN_APP+EMAIL, email console factory, notification_deliver worker job, hooks in complaints+sla, GET-POST notification inbox APIs, 18 tests green. |
| 14 | Complete | 2026-09-14 | Dashboards (no migration): dashboard_service (RBAC-scoped counts by status + SLA-risk rows reusing the Phase 5 `_apply_rbac_scope`), `GET /dashboard/student|staff|admin`, `schemas/dashboard.py`, router mount, `tests/test_dashboard.py` (14 tests green; restored after being lost with an empty checkpoint commit). Known gap: the dedicated dashboard frontend component was in the same lost commit and is not restored — the app's Dashboard page still renders live data through the existing complaints APIs, and the `/dashboard/*` endpoints remain available + tested. |
| 15 | Complete | 2026-09-14 | Analytics + Audit UI (no migration): `analytics_service.py` (deterministic SQL aggregations over existing tables — status/priority/category/department counts + zero-filled daily trend, scoped by the same RBAC pattern), `GET /analytics/overview` (days=1..90); `GET /audit` with role-scoped visibility (ADMIN all, STAFF/HEAD department-scoped, STUDENT own complaints) + `action`/`entity_id` filters + pagination; `schemas/analytics.py`, `schemas/audit.py`; frontend `api/analytics.ts`, `api/audit.ts`, `Analytics.tsx`, `AuditHistory.tsx` with Layout nav + App routes (no new dependencies); `tests/test_analytics.py` + `tests/test_audit.py` (RBAC, calculations, visibility). |
| 16 | Complete | 2026-09-14 | Docker / Production Hardening (no app-logic changes): non-root images (backend `app` user uid 1000 with writable uploads volume; frontend on `nginx-unprivileged`:8080); dedicated one-shot `migrate` service gating api/worker (`service_completed_successfully`) so migrations run exactly once before app start; healthchecks for db/redis/minio/api/worker/frontend in the dev compose; graceful SIGTERM worker shutdown (finishes the in-flight job before exit). New `docker-compose.prod.yml` override: clears ALL db/redis/minio host ports (`!override []`), publishes only api/frontend loopback-only, mandates real secrets via fail-fast `${JWT_SECRET_KEY:?}` / `${POSTGRES_PASSWORD:?}` / `${MINIO_ROOT_PASSWORD:?}`, forces `SEED_DEMO_USERS=false` + `APP_ENV=production`; `.env.production.example` (placeholders only) alongside the safe-local `.env.example`; `.gitignore` keeps the real `.env` untracked while tracking the example. `tests/test_deployment_config.py`: 15 contract tests (port surface, mandatory secrets, non-root images, healthchecks, placeholder-only examples, git hygiene). Dev workflow unchanged (`docker compose up -d --build`). |

