# SmartCampus — Architecture

## Purpose

This document is the single source of truth for how SmartCampus is built and why. It defines the system context, runtime components, provider abstractions, the Smart Engine, SLA/escalation design, security model, and the Semester 1 / Semester 2 cloud topologies. It must be read before implementing any phase.

## 1. Guiding Principles

1. **Modular monolith first.** One deployable FastAPI application (API + worker) with clear internal modules. No microservices in Semester 1.
2. **Cloud-provider independence.** Business logic never calls a cloud SDK directly. All provider-specific behavior lives behind service interfaces and is selected by environment variables.
3. **Explainable intelligence.** The Smart Engine is deterministic, rule-based, and produces human-readable explanations. No external AI/LLM API in the core path.
4. **Config via environment.** Secrets and provider choices come from `.env` / environment variables, never hardcoded.
5. **Database is the source of truth.** Queues and Redis are best-effort infrastructure; events are at-least-once and handlers must be idempotent.
6. **Files go to object storage.** PostgreSQL stores metadata only; large binaries never enter the database.
7. **Secure by default.** JWT + RBAC on every route; validation on every input; audit trail on every mutation.

## 2. System Context

```
                    ┌───────────────────────────────┐
                    │  Students, Faculty, Staff,    │
                    │  Dept. Heads, PBL Coord, Admin│
                    └──────────────┬────────────────┘
                                   │ HTTPS (REST + JWT)
                                   ▼
                        ┌───────────────────────┐
                        │    React Frontend     │
                        │   (role dashboards)   │
                        └──────────┬────────────┘
                                   │ /api/v1 (HTTPS)
                                   ▼
                 ┌─────────────────────────────────┐
                 │      FastAPI Backend            │
                 │        (modular monolith)       │
                 └──────┬──────────┬──────────┬────┘
                        │          │          │
                 ┌──────┘          │          └─────────┐
                 ▼                 ▼                    ▼
            PostgreSQL       Smart Engine          StorageService
                 │         (classify, priority,      local / s3
                 │          duplicate, routing,
                 │          assignment)
                 │                 │
                 │                 ▼
                 │          QueueService.publish()
                 │                 │
                 │        ┌────────┴────────┐
                 │        ▼                 ▼
                 │      Redis          Background Worker
                 │                     (notifications, SLA
                 │                    watchdog, escalation,
                 │                        analytics)
                 └──────────┬──────────────┘
                            ▼
                 Monitoring · Logging · Health
```

## 3. Why a Modular Monolith

- One codebase, one CI pipeline, one mental model — appropriate for an academic, two-semester project.
- The **worker shares the same models, services, and Smart Engine modules** as the API — no duplicated logic and no service-to-service HTTP in Semester 1.
- Internal boundaries (services, providers, smart modules) are designed so a future split into microservices is mechanical, not a rewrite.
- Keeps Semester 1 deployable on a single free VM while API and worker still run as separate processes.

## 4. Runtime Components

| Component  | Process             | Technology                | Responsibility                                      |
| ---------- | ------------------- | ------------------------- | --------------------------------------------------- |
| `api`      | Uvicorn/Gunicorn    | FastAPI + SQLAlchemy      | HTTP API, auth, complaint-workflow orchestration     |
| `worker`   | long-running Python | queue consumer + watchdog | notifications, SLA watchdog, escalations, analytics  |
| `db`       | PostgreSQL 16       | standard Postgres         | persistence — the single source of truth             |
| `cache`    | Redis 7             | standard Redis            | queue broker now; caching in Semester 2              |
| `storage`  | filesystem / S3 API | `StorageService`          | complaint attachments (metadata stays in the DB)     |
| `frontend` | Nginx (prod)/Vite   | React SPA                 | role-based UI, reverse-proxied in production         |

## 5. Backend Module Map

```
backend/
├── app/
│   ├── main.py                  # FastAPI app factory, routers, middleware
│   ├── core/
│   │   ├── config.py            # Pydantic-Settings — everything from env
│   │   ├── security.py          # JWT create/verify, password hashing
│   │   ├── permissions.py       # RBAC dependency factories
│   │   └── logging.py           # JSON structured logging
│   ├── db/
│   │   ├── base.py              # SQLAlchemy declarative base
│   │   ├── session.py           # engine/session management
│   │   └── seed.py              # roles, departments, categories, SLA, admin
│   ├── models/                  # SQLAlchemy ORM (one file per aggregate)
│   ├── schemas/                 # Pydantic request/response DTOs
│   ├── api/v1/                  # route modules (see API groups)
│   ├── services/                # business logic: complaint, assignment, SLA,
│   │                            #   notification, analytics, audit
│   ├── smart/                   # Smart Engine (see section 7)
│   ├── providers/               # abstractions + implementations
│   │   ├── storage/  base.py | local.py | s3.py | factory.py
│   │   ├── queue/    base.py | redis_queue.py | sqs_queue.py | factory.py
│   │   ├── email/    base.py | console_email.py | smtp_email.py | factory.py
│   │   └── events.py            # event name constants + payload schemas
│   ├── worker/
│   │   ├── worker.py            # entry: consume queue + run watchdog
│   │   └── handlers.py          # event handler registry (idempotent)
│   └── utils/text.py            # normalization, tokenization, similarity
└── tests/                       # pytest suite per module
```

## 6. Provider Abstraction Layer

The entire provider-independence requirement is satisfied by **one pattern**: define an ABC in `providers/<domain>/base.py`, implement one class per provider, and select the implementation via a factory that reads `Settings`. Application code (services, API routes, worker) depends only on the ABCs.

### 6.1 StorageService

```python
class StorageService(ABC):
    async def upload(self, filename: str, content: bytes,
                     content_type: str, *, prefix: str) -> StoredObject: ...
    async def download(self, object_key: str) -> BinaryIO: ...
    async def delete(self, object_key: str) -> None: ...
    def get_download_url(self, object_key: str, *, expires_secs: int) -> str: ...
```

- `LocalStorage` — writes under `UPLOAD_DIR`; download URL is an authenticated app route.
- `S3Storage` — boto3 client; presigned GET/PUT URLs for upload/download (added in Semester 1 but fully utilizable in Semester 2).
- Factory: `get_storage()` reads `STORAGE_PROVIDER`. `StoredObject` = `{object_key, url, size, content_type, sha256}`; only metadata is persisted.

### 6.2 QueueService

```python
class QueueService(ABC):
    def publish(self, event: str, payload: dict,
                *, delay_seconds: int | None = None) -> None: ...
    def consume(self, handler: Callable) -> None:   # provider run-loop
```

- `RedisQueueService` — JSON messages in Redis lists (worker pops or uses RQ-style jobs), idempotent by `event_id`.
- `SQSQueueService` — the Semester 2 addition; identical interface, so **no business-logic change**.
- Factory: `get_queue()` reads `QUEUE_PROVIDER`.

### 6.3 EmailService

```python
class EmailService(ABC):
    async def send(self, to: str, subject: str, body: str, *, template: str | None = None) -> None
```

- `ConsoleEmailService` (dev, logs to stdout) · `SMTPEmailService` · HTTP-provider impl (Semester 2/hardening). Factory reads `EMAIL_PROVIDER`.

### 6.4 Environment-driven settings (pydantic-settings)

```dotenv
DATABASE_URL=postgresql+psycopg://smartcampus:...@db:5432/smartcampus
REDIS_URL=redis://redis:6379/0
QUEUE_PROVIDER=redis            # redis | sqs
STORAGE_PROVIDER=local          # local | s3
STORAGE_BUCKET=
STORAGE_REGION=
JWT_SECRET=                     # required in prod
JWT_EXPIRATION_MINUTES=30
CORS_ORIGINS=https://app.smartcampus.example
EMAIL_PROVIDER=console          # console | smtp | http
SMTP_HOST= SMTP_PORT= SMTP_USER= SMTP_PASSWORD=
SMART_PRIORITY_WEIGHTS=...      # JSON, see section 7.2
DUPLICATE_SIMILARITY_THRESHOLD=0.55
```

### 6.5 Event catalogue

`COMPLAINT_CREATED`, `STATUS_CHANGED`, `COMPLAINT_RESOLVED`, `COMPLAINT_ASSIGNED`, `COMPLAINT_ESCALATED`, `COMMENT_ADDED` — the six notification types actually implemented (`backend/app/models/notification.py`, `backend/app/services/notification_service.py`). No `SLA_WARNING` / `SLA_BREACHED` types exist.

Only sensible things are async — blocking work (classify, priority, routing) runs inside the request in Semester 1; notifications, SLA watchdog, escalations and analytics refresh are queued.

## 7. Smart Engine

Deterministic, rule-based, explainable, and pluggable. Each sub-engine is an independent class in `app/smart/`, unit-testable in isolation. The design allows an ML/LLM implementation to be swapped in later behind the exact same interface — nothing in the rest of the app knows which implementation runs.

### 7.1 Classification (`RuleBasedClassifier`)

Pipeline (synchronous, in-request):

1. **Normalize** — lowercase, strip punctuation, collapse whitespace, expand known abbreviations (`proj → projector`, `AC → air conditioning`, `wifi → wi-fi`).
2. **Tokenize** — split to token set (optionally drop stopwords kept in the keyword dictionaries).
3. **Category match** — for each category, count dictionary keyword hits (synonyms/aliases per category, loaded from a YAML that is part of the codebase and admin-editable at runtime later).
4. **Issue/entity extraction** — match against an issue-entity dictionary (projector, AC, fan, water leak, lib books, LMS/portal, bus route, menu, etc.).
5. **Location extraction** — regex patterns for room/building codes (`D204`, `A-12`, `Library 3rd floor`, `Hostel Block B`).

Output: `category_id`, `issue`, `location`, `confidence`, `matched_keywords`, `unknown_terms` (for later tuning). Verified by a test corpus, e.g. `"The projector in classroom D204 is not working."` ⇒ `Classroom Malfunction / Projector / D204`.

### 7.2 Priority Engine (`PriorityEngine`)

A weighted score with 0–100 bounds, tiered into the required priorities:

```
score = round(100 *
   ( w_sev * severity          # LOW=0.2 MEDIUM=0.4 HIGH=0.7 CRITICAL=1.0
   + w_aff  * affected_factor  # 1→0.2, 2-5→0.4, 6-20→0.7, >20→1.0
   + w_loc  * location_factor  # from location importance table (labs/classrooms > others)
   + w_iss  * issue_risk       # from issue risk table (electrical/fire/water > cosmetic)
   + w_time * pending_factor ) # 0→0.0, grows to 1.0 as time passes SLA deadline
) / (w_sev + w_aff + w_loc + w_iss + w_time)
```

- Tiers: `LOW < 40`, `MEDIUM 40–69`, `HIGH 70–84`, `CRITICAL ≥ 85`.
- Weights come from `SMART_PRIORITY_WEIGHTS` (env) — configurable, not hardcoded.
- The engine returns `priority`, `score`, and `elements: [{factor, value, rationale}]` so any priority decision is **explainable** and stored on the complaint (`priority_explanation` jsonb).

### 7.3 Duplicate Detection (`DuplicateDetector`)

1. Candidate retrieval — SQL on category + location + shared top keywords (indexed).
2. Similarity — **token Jaccard** on normalized text (Sem 1) against candidate complaints.
3. If score ≥ threshold (`DUPLICATE_SIMILARITY_THRESHOLD`, default `0.55`), the complaint is flagged `is_duplicate` and linked via `duplicate_groups` to the **master incident** (lowest ticket-number/oldest active complaint).

Upgrade path (Semester 2): offload to TF-IDF + cosine similarity (scikit-learn) or embeddings; the detector class keeps its interface, so callers never change. Staff/admins may also merge manually.

### 7.4 Routing Engine (`RoutingEngine`)

Deterministic mapping `(category, issue) → department`:

| Example output | Routed department |
| --- | --- |
| PBL complaints | PBL Management |
| Projector / classroom | Classroom Maintenance |
| Attendance issues | Attendance Dept |
| Examination issues | Examination Dept |
| IT / portal issues | IT & Student Portal |

Default fallback: the category's `default_department_id`. The mapping table ships in seed data and can be edited in the DB.

### 7.5 Assignment Engine (`AssignmentEngine`)

Rules-based staff pick:

1. Candidates = active STAFF users in the routed department.
2. Sort by ascending **open workload** (open, non-terminal assigned complaints), then by smallest user id (stable tie-break).
3. Pick the first; create an `assignment_history` row with `assignment_type=AUTO`.

The API layer orchestrates the engines through the service layer (`backend/app/services/assignment_service.py` for route/assign, `notification_service.py` for notify, `sla_service.py` for SLA/escalation) in the sequence **classify → prioritize → route → assign → notify**. There is no class named `ComplaintWorkflowService` in the codebase.

## 8. SLA & Escalation

- `sla_rules` rows: `{priority, resolve_within_hours, warning_at_pct (e.g. 0.8), escalate_after_hours, escalation_target_role}`. Category-specific overrides allowed.
- On classification, `complaints.sla_due_at = now + resolve_within_hours`.
- Periodic escalation sweep (`run_escalation_pass` in `backend/app/services/sla_service.py`, also wired as the worker `sla_escalation_sweep` job in `backend/app/worker/jobs.py` and exposed on demand via `POST /sla-rules/run-escalation-pass`): evaluates every open, SLA-stamped complaint in deterministic `(ticket_number, id)` order and escalates those whose escalation window is due (assign higher role/head, bump status to `ESCALATED`, emit a `COMPLAINT_ESCALATED` notification, audit-log). SLA state itself (`NO_SLA` / `ON_TRACK` / `WARNING` / `BREACHED` / `RESOLVED_OK` / `RESOLVED_LATE`) is computed, never stored as a column. No `SLA_WARNING` / `SLA_BREACHED` notification types exist.
- All thresholds come from the DB/config — **no hardcoded SLA values in code**.

## 9. Security Architecture

- bcrypt password hashing; short-lived JWT access tokens + opaque DB-backed refresh tokens with **rotation** (each refresh consumes the presented token and issues a new one; replay of a consumed token is rejected). This is implemented in Phase 3 and reinforced by the Phase 19 hardening tests.
- RBAC dependency factories: `require_roles(["ADMIN", ...])` on every route; object-level checks (a student may only see their own complaints).
- Input validation via Pydantic schemas on every endpoint; attachment validation (extension allowlist, size head limit, content sniff, sha256 recorded).
- CORS restricted to configured origins; `X-Content-Type-Options`, security headers via middleware.
- Structured audit logging (`audit_logs`) on create/update/delete/assign/escalate with old/new values, actor, IP, UA.
- Errors sanitized (no stack traces / internal details leaked); global exception handlers return safe JSON.
- No secrets in code or logs; `.env` + provider secret managers (Secrets in K8s during Semester 2).

## 10. Complaint Lifecycle (Sequence)

```
Student submits (title, description, category?, attachments)
  → POST /api/v1/complaints
  → request pipeline (sync, in `backend/app/api/v1/complaints.py` + services):
       classify        → category, issue, location, confidence
       prioritize      → priority, score, explanation
       route           → department
       assign          → staff (auto if candidates exist)
       SLA due_at      → sla_due_at
       save + status_history + audit_log
  → publish COMPLAINT_ASSIGNED / COMPLAINT_CREATED
Worker:
  → notification handler → in-app (+ email) notifications
  → periodic `run_escalation_pass` (`sla_escalation_sweep` job) → escalate due complaints → `COMPLAINT_ESCALATED` notify chain
Staff:
  → accept → status IN_PROGRESS
  → add resolution notes (internal comments)
  → resolve → COMPLAINT_RESOLVED → notify reporter, ask feedback
```

## 11. Local Development Architecture (Docker Compose)

```
┌──────────────── docker compose ────────────────┐
│  frontend (vite:5173 → proxy /api → api)      │
│  api         (uvicorn :8000)                  │
│  worker      (queue consumer + watchdog)      │
│  db          (postgres:16, volume pgdata)     │
│  redis       (redis:7, volume)                │
│  storage     (volume ./uploads, STORAGE=local)│
└───────────────────────────────────────────────┘
```

One command: `docker compose up`. `.env` supplies `DATABASE_URL` etc. `alembic upgrade head` + `python -m app.db.seed` run via an init container/CI step.

## 12. Semester 1 Cloud Architecture (Oracle Cloud primary)

```
           Internet
              │ HTTPS (Caddy auto-TLS)
              ▼
   ┌──────────────────────────── VM (OCI Always Free, A1.Flex) ──┐
   │  Caddy → frontend (nginx serving built SPA)                │
   │  Caddy → /api/v1 → api container (gunicorn+uvicorn)        │
   │  api ── worker (same image, second process)                │
   │  db (postgres:16, Docker volume)                           │
   │  redis (redis:7, Docker volume)                            │
   │  minio (S3-compatible object storage, Docker volume)       │
   └────────────────────────────────────────────────────────────┘
   * 20 GB OCI Object Storage (or MinIO) → STORAGE_PROVIDER=s3
   * OCI Email Delivery (3 000 emails/month free) → EMAIL_PROVIDER=smtp/http
   * 10 TB/month egress included
```

Why this satisfies every Semester-1 cloud requirement for $0 and **nothing expires**: real VM, real HTTPS, cloud-hosted frontend & backend, PostgreSQL, Redis durable on disk, separate background worker, object storage, health checks and logs, dockerized.

### Render variant (easiest, with honest caveats)

- Web service (free) + free Postgres (**1 GB, expires after 30 days** — plan a refresh/backup) + free Key Value (**in-memory only**, data lost on restart).
- **No free Background Worker instance type** → in Semester 1 run the worker loop as a thread inside the web service (still behind `QueueService`) with `QUEUE_PROVIDER=redis` (or `embedded` fallback); upgrade to a paid worker / SQS in Semester 2.
- No persistent disk → **use `STORAGE_PROVIDER=s3`** with an external S3-compatible bucket (OCI/B2/MinIO), not local disk.
- SMTP ports blocked on free tier → use an HTTP/SMTP-gateway provider; rely on in-app notifications.

## 13. Semester 2 Cloud Architecture (Kubernetes)

```
                     ┌────────────── Cluster (EKS/K3s/OKE) ───────────────┐
     HTTPS ├── Ingress ──► api (Deployment, replicas=N, HPA on CPU/RPS) │
             │               └── DB (managed Postgres, multi-AZ)         │
             │               └── Redis (managed or operator)             │
             │               └── S3 bucket (S3Storage)                   │
     Queue  ├── SQS ──► worker (Deployment, HPA on queue depth)          │
             └── ConfigMaps (non-secret config) + Secrets (credentials) │
└───────────────────────────────────────────────────────────────────────┘
   Observability: Prometheus/Grafana, structured logs, OpenTelemetry
   CI/CD: GitHub Actions → build → registry → helm/kubectl rollout
   HA/DR: multi-AZ replicas, RPO/RTO drills, backup restore tests
```

Nothing in `app/` needs to change: `QUEUE_PROVIDER=sqs`, `STORAGE_PROVIDER=s3` and new env vars select the Semester 2 components.

## 14. Monitoring, Logging & Health

- `GET /api/v1/health/live` (public liveness probe — process up) and `GET /api/v1/health/queue` (public queue probe — Redis reachability + pending-job count, `backend/app/api/v1/health.py`). No `/health/ready` and no `/metrics` endpoint exist.
- Structured JSON logs (request id, user id, latency) to stdout; collected by Docker / OCI Logging in cloud deployments.
- Logging middleware plus request-id/user-id context; no `/metrics` (Prometheus) endpoint is implemented.
- Versioned diagnostics endpoint + decoupled component status cards in the Admin "System Health" page.

## 15. Migration Path S1 → S2

| Concern  | Semester 1                           | Semester 2                                | Change needed |
| -------- | ------------------------------------ | ----------------------------------------- | ------------- |
| Queue    | `RedisQueueService`                  | `SQSQueueService`                         | env only      |
| Storage  | `LocalStorage` / `S3Storage` (MinIO) | AWS S3 / OCI Object Storage               | env only      |
| Deploy   | Docker Compose on one VM / Render    | Kubernetes + HPA + Ingress                | new manifests |
| Scaling  | single API + single worker process   | replicas, autoscaling, load balancer      | infra only    |
| Email    | console / SMTP                       | HTTP provider / SES                       | env only      |
| DB       | single instance                      | managed multi-AZ + read replica           | ops only      |
| CI/CD    | git + manual deploy scripts          | GitHub Actions full pipeline              | new files     |