# SmartCampus — Database Schema

## Design Principles

- **Standard PostgreSQL only** — no provider-specific types/extensions. Works identically on your VM, Render, Neon, RDS, OCI, Supabase.
- **UUID primary keys** everywhere (safe for distributed/merged data later).
- **snake_case** naming for tables/columns.
- Every table has `created_at` and (where mutable) `updated_at` as `TIMESTAMPTZ` (UTC).
- Foreign keys enforce referential integrity; soft-delete via `is_active`/`is_deleted` where needed.
- Indexes follow the query patterns (filters by status/priority/department, date ranges, text search).
- **Files never live in the DB** — only metadata (`complaint_attachments`).
- All schema changes are Alembic migrations created in Phase 2 and extended per phase.

## Implementation Status (Phase 2)

Implemented as SQLAlchemy 2.0 ORM models (`backend/app/models/`, one file per aggregate) plus a single initial Alembic revision `469efd093aa6` ("initial_schema"). All 14 tables above exist exactly as specified, with these concrete decisions:

- **Deterministic naming** (`app/db/base.py`): `pk_<table>`, `fk_<table>_<column>_<reftable>`, `uq_<table>_<column>`, explicit names for composite/partial indexes, `ck_<table>_<rule>` for checks - so future Alembic autogenerate diffs stay clean.
- **UUID PKs**: server default `gen_random_uuid()` (PostgreSQL >= 13 core function, no extension) plus a Python-side `uuid.uuid4()` default.
- **Timestamps**: `TIMESTAMPTZ` via `DateTime(timezone=True)`; `created_at` on every table, `updated_at` on mutable tables (`users`, `departments`, `complaint_categories`, `complaints`, `sla_rules`) with ORM-level `onupdate=now()`.
- **Ticket numbers**: sequence `ticket_number_seq` + BEFORE INSERT trigger `trg_complaints_ticket_number` stamps `SC-<YYYY>-<6-digit-seq>` when omitted.
- **FK delete behaviour**: acting-user references are `RESTRICT` (reported_by, author, uploader, assignee of an assignment); optional links are `SET NULL` (assigned_to, master_incident_id, head_user_id, audit_logs.user_id, changed_by); owned child rows cascade (attachments, assignments, comments, status history, notifications, duplicate groups).
- **CHECKs**: all documented rules below, additionally `users.email = lower(email)`, `priority_score BETWEEN 0 AND 100`, assignment type/status value domains, notification channel domain, duplicate similarity bounds and `master <> member`, SLA escalate window positivity.
- **Partial index**: `ix_users_active_by_department ON users (department_id) WHERE is_active` implements the "active staff per department" lookup; role filtering stays in the query because PG partial-index predicates cannot reference other tables.
- **Circular FK**: `users.department_id -> departments.id` and `departments.head_user_id -> users.id` are created in two steps inside the migration (PostgreSQL cannot create forward references).
- **Seed framework**: `app/db/seed.py` idempotently upserts 6 roles, 13 departments, 13 categories and 4 priority-only SLA rules (keyed on unique codes / category+priority). Demo users and the complaint corpus arrive in Phase 3+ (needs password hashing).

## Conventions

- Statuses/priorities are PostgreSQL `ENUM` types (defined in the first migration).
- Ticket numbers are generated as `SC-YYYY-<6-digit-seq>` (unique, human-friendly, indexed).
- `jsonb` is used only where truly dynamic (priority explanation, old/new audit values).

## Entity–Relationship Overview

```
roles ──< users ─>── departments (head)
            │  │
            │  └───── reported_by
            │  └───── assigned_to (current)
            │
departments ─< complaint_categories (default department)
                 │
                 │        complaint_attachments ─> users (uploaded_by)
                 ▼        complaint_comments ──────> users (author)
complaints ─────────> complaint_status_history ───> users (changed_by)
   │  │     │        assignments ──> users (assigned_to/assigned_by)
   │  │     │        notifications ─> users (recipient)
   │  │     │        duplicate_groups: master complaint <─> member complaint
   │  │     └───< sla_rules (category-specific rules)
   │  └───< users (assigned_to current)
   └───< complaint_categories
audit_logs ───> users (actor, nullable)
```

## Table List

1. `roles`
2. `users`
3. `departments`
4. `complaint_categories`
5. `complaints`
6. `complaint_attachments`
7. `assignment_history`
8. `complaint_comments`
9. `complaint_status_history`
10. `sla_rules`
11. `notifications`
12. `duplicate_groups`
13. `audit_logs`
14. `refresh_tokens` (auth support table)

## Tables (Detailed)

### roles

| Column      | Type        | Constraints            | Notes                              |
| ----------- | ----------- | ---------------------- | ---------------------------------- |
| id          | SMALLSERIAL | PK                     |                                    |
| code        | VARCHAR(32) | UNIQUE NOT NULL        | STUDENT/FACULTY/STAFF/DEPARTMENT_HEAD/PBL_COORDINATOR/ADMIN |
| name        | VARCHAR(100)| NOT NULL               | human label                        |
| description | TEXT        | NULL                   |                                    |
| created_at  | TIMESTAMPTZ | NOT NULL DEFAULT now() |                                    |

### users

| Column           | Type          | Constraints             | Notes                              |
| ---------------- | ------------- | ----------------------- | ---------------------------------- |
| id               | UUID          | PK DEFAULT gen_random_uuid() |                                |
| email            | VARCHAR(255)  | UNIQUE NOT NULL         | lowercased, unique index            |
| full_name        | VARCHAR(150)  | NOT NULL                |                                    |
| roll_no          | VARCHAR(32)   | NULL                    | students only                      |
| phone            | VARCHAR(20)   | NULL                    |                                    |
| password_hash    | VARCHAR(255)  | NOT NULL                | bcrypt                             |
| role_id          | SMALLINT      | FK → roles.id NOT NULL  |                                    |
| department_id    | UUID          | FK → departments.id NULL| staff/head/PBL assignment          |
| skills           | JSONB         | DEFAULT '[]'            | column exists from Phase 2; not used for assignment (assignment ignores skill tags) |
| is_active        | BOOLEAN       | NOT NULL DEFAULT TRUE  | soft deactivate                    |
| last_login_at    | TIMESTAMPTZ   | NULL                    |                                    |
| created_at       | TIMESTAMPTZ   | NOT NULL DEFAULT now() |                                    |
| updated_at       | TIMESTAMPTZ   | NOT NULL DEFAULT now() |                                    |

- Indexes: `(role_id)`, `(department_id)`, `(is_active)`, partial index on **active staff per department**.

### departments

| Column         | Type          | Constraints             | Notes                        |
| -------------- | ------------- | ----------------------- | ---------------------------- |
| id             | UUID          | PK                      |                              |
| name           | VARCHAR(120)  | UNIQUE NOT NULL         | e.g. Classroom Maintenance   |
| code           | VARCHAR(40)   | UNIQUE NOT NULL         | e.g. CLASSROOM_MAINTENANCE   |
| description    | TEXT          | NULL                    |                              |
| head_user_id   | UUID          | FK → users.id NULL      | department head              |
| is_active      | BOOLEAN       | NOT NULL DEFAULT TRUE  |                              |
| created_at     | TIMESTAMPTZ   | NOT NULL DEFAULT now() |                              |
| updated_at     | TIMESTAMPTZ   | NOT NULL DEFAULT now() |                              |

### complaint_categories

| Column                | Type          | Constraints                  | Notes                          |
| --------------------- | ------------- | ---------------------------- | ------------------------------ |
| id                    | UUID          | PK                           |                                |
| code                  | VARCHAR(50)   | UNIQUE NOT NULL              | PBL_MANAGEMENT, CLASSROOM_MALFUNCTION, LABORATORY, LIBRARY, EXAMINATION, ATTENDANCE, HOSTEL, INFRASTRUCTURE, TRANSPORT, IT_PORTAL, CANTEEN, SPORTS_EVENTS, OTHER |
| name                  | VARCHAR(120)  | NOT NULL                     |                                |
| description           | TEXT          | NULL                         |                                |
| default_department_id | UUID          | FK → departments.id NOT NULL | routing fallback               |
| is_active             | BOOLEAN       | NOT NULL DEFAULT TRUE        |                                |
| created_at            | TIMESTAMPTZ   | NOT NULL DEFAULT now()       |                                |
| updated_at            | TIMESTAMPTZ   | NOT NULL DEFAULT now()       |                                |

### complaints (core aggregate)

| Column                | Type           | Constraints                  | Notes                                 |
| --------------------- | -------------- | ---------------------------- | ------------------------------------- |
| id                    | UUID           | PK                           |                                       |
| ticket_number         | VARCHAR(20)    | UNIQUE NOT NULL              | SC-2026-000001                        |
| title                 | VARCHAR(200)   | NOT NULL                     |                                       |
| description           | TEXT           | NOT NULL                     |                                       |
| category_id           | UUID           | FK → complaint_categories.id | set by classifier / student           |
| issue                 | VARCHAR(100)   | NULL                         | extracted entity (e.g. Projector)     |
| location              | VARCHAR(120)   | NULL                         | extracted (e.g. D204)                 |
| reported_by           | UUID           | FK → users.id NOT NULL       | reporter                              |
| department_id         | UUID           | FK → departments.id NOT NULL | routed destination                    |
| assigned_to           | UUID           | FK → users.id NULL           | current assignee                      |
| priority              | SMARTPRIORITY  | NOT NULL DEFAULT 'MEDIUM'    | LOW/MEDIUM/HIGH/CRITICAL              |
| priority_score        | NUMERIC(5,2)   | NULL                         | explainable score (0–100)             |
| priority_elements     | JSONB          | NULL                         | factor breakdown + rationale          |
| severity              | SMARTSEVERITY  | NOT NULL DEFAULT 'MEDIUM'    | reporter-chosen impact                |
| affected_users_count  | INTEGER        | NOT NULL DEFAULT 1 CHECK (>=1) |                                    |
| status                | SMARTSTATUS    | NOT NULL DEFAULT 'SUBMITTED' | workflow state                        |
| is_duplicate          | BOOLEAN        | NOT NULL DEFAULT FALSE       |                                       |
| master_incident_id    | UUID           | FK → complaints.id NULL      | set when duplicate                    |
| sla_rule_id           | UUID           | FK → sla_rules.id NULL       | applied rule                          |
| sla_due_at            | TIMESTAMPTZ    | NULL                         | computed from SLA rule                |
| escalated_count       | INTEGER        | NOT NULL DEFAULT 0           | Phase 11 escalation counter           |
| first_response_at     | TIMESTAMPTZ    | NULL                         | first reporter-visible staff response |
| resolved_at           | TIMESTAMPTZ    | NULL                         |                                       |
| feedback_rating       | SMALLINT       | NULL CHECK (1..5)            | reporter feedback                     |
| created_at            | TIMESTAMPTZ    | NOT NULL DEFAULT now()      |                                       |
| updated_at            | TIMESTAMPTZ    | NOT NULL DEFAULT now()      |                                       |

- Indexes: `(status, priority)`, `(department_id, status)`, `(category_id, location)`, `(reported_by)`, `(assigned_to, status)`, `(sla_due_at)`, `(created_at)`.
- `ticket_number` generated by trigger/sequence: `SC-<YYYY>-<seq>`.
- Status workflow: `SUBMITTED → CLASSIFIED → ASSIGNED → IN_PROGRESS → RESOLVED → CLOSED`, with `REJECTED` and `ESCALATED` as legal branches.

### complaint_attachments

| Column           | Type          | Constraints                | Notes                          |
| ---------------- | ------------- | -------------------------- | ------------------------------ |
| id               | UUID          | PK                         |                                |
| complaint_id     | UUID          | FK → complaints.id NOT NULL |                                |
| uploaded_by      | UUID          | FK → users.id NOT NULL     |                                |
| file_name        | VARCHAR(255)  | NOT NULL                   | original name                  |
| content_type     | VARCHAR(120)  | NOT NULL                   | allowlist checked              |
| storage_provider | VARCHAR(20)   | NOT NULL                   | local / s3                     |
| object_key       | VARCHAR(500)  | NOT NULL                   | provider key or relative path  |
| file_size_bytes  | BIGINT        | NOT NULL CHECK (>=0)       |                                |
| sha256_hash      | CHAR(64)      | NOT NULL                   | integrity verification         |
| created_at       | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                                |

- UNIQUE `(complaint_id, sha256_hash)` prevents duplicate uploads.

### assignment_history

| Column          | Type          | Constraints                | Notes                                |
| --------------- | ------------- | -------------------------- | ------------------------------------ |
| id              | UUID          | PK                         |                                      |
| complaint_id    | UUID          | FK → complaints.id NOT NULL |                                      |
| assigned_to     | UUID          | FK → users.id NOT NULL     |                                      |
| assigned_by     | UUID          | FK → users.id NULL         | NULL = system auto-assigned          |
| assignment_type | VARCHAR(20)   | NOT NULL DEFAULT 'AUTO'    | AUTO / MANUAL / REASSIGNED / ESCALATION |
| status          | VARCHAR(20)   | NOT NULL DEFAULT 'PENDING' | PENDING / ACCEPTED / REJECTED        |
| notes           | TEXT          | NULL                       |                                      |
| created_at      | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                                      |

### complaint_comments

| Column       | Type          | Constraints                | Notes                     |
| ------------ | ------------- | -------------------------- | ------------------------- |
| id           | UUID          | PK                         |                           |
| complaint_id | UUID          | FK → complaints.id NOT NULL |                           |
| author_id    | UUID          | FK → users.id NOT NULL     |                           |
| body         | TEXT          | NOT NULL                   |                           |
| is_internal  | BOOLEAN       | NOT NULL DEFAULT FALSE     | staff-only note if TRUE   |
| created_at   | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                           |

### complaint_status_history

| Column       | Type          | Constraints                | Notes                  |
| ------------ | ------------- | -------------------------- | ---------------------- |
| id           | UUID          | PK                         |                        |
| complaint_id | UUID          | FK → complaints.id NOT NULL |                        |
| from_status  | SMARTSTATUS   | NULL                       | NULL for creation      |
| to_status    | SMARTSTATUS   | NOT NULL                   |                        |
| changed_by   | UUID          | FK → users.id NULL         | NULL = system          |
| comment      | TEXT          | NULL                       |                        |
| changed_at   | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                        |

### sla_rules

| Column                 | Type          | Constraints                | Notes                                  |
| ---------------------- | ------------- | -------------------------- | -------------------------------------- |
| id                     | UUID          | PK                         |                                        |
| name                   | VARCHAR(120)  | NOT NULL                   | e.g. "CRITICAL default"                |
| category_id            | UUID          | FK → complaint_categories.id NULL | NULL = applies to all categories |
| priority               | SMARTPRIORITY | NOT NULL                   | rule keyed by priority                 |
| resolve_within_hours   | NUMERIC(6,2)  | NOT NULL CHECK (>0)        | SLA window                             |
| warning_at_pct         | NUMERIC(3,2)  | NOT NULL DEFAULT 0.80 CHECK (0<pct<=1) | reminder trigger           |
| escalate_after_hours   | NUMERIC(6,2)  | NULL                       | if set, escalation deadline             |
| escalation_target_role_id | SMALLINT   | FK → roles.id NULL         | who receives escalation                 |
| is_active              | BOOLEAN       | NOT NULL DEFAULT TRUE      |                                        |
| created_at             | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                                        |
| updated_at             | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                                        |

- Seed: CRITICAL 4h, HIGH 12h, MEDIUM 24h, LOW 72h (`warning_at_pct=0.8`).
- Lookup order: category-specific → priority-only → default.

### notifications

| Column       | Type          | Constraints                | Notes                          |
| ------------ | ------------- | -------------------------- | ------------------------------ |
| id           | UUID          | PK                         |                                |
| user_id      | UUID          | FK → users.id NOT NULL     | recipient                      |
| type         | VARCHAR(40)   | NOT NULL                   | COMPLAINT_CREATED, STATUS_CHANGED, COMPLAINT_RESOLVED, COMPLAINT_ASSIGNED, COMPLAINT_ESCALATED, COMMENT_ADDED |
| title        | VARCHAR(200)  | NOT NULL                   |                                |
| body         | TEXT          | NOT NULL                   |                                |
| complaint_id | UUID          | FK → complaints.id NULL    | context                        |
| channel      | VARCHAR(10)   | NOT NULL DEFAULT 'IN_APP'  | IN_APP / EMAIL                 |
| is_read      | BOOLEAN       | NOT NULL DEFAULT FALSE     |                                |
| created_at   | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                                |

- Index: `(user_id, is_read, created_at)`.

### duplicate_groups

| Column               | Type          | Constraints                | Notes                     |
| -------------------- | ------------- | -------------------------- | ------------------------- |
| id                   | UUID          | PK                         |                           |
| master_complaint_id  | UUID          | FK → complaints.id NOT NULL | master incident         |
| member_complaint_id  | UUID          | FK → complaints.id NOT NULL | grouped complaint       |
| similarity_score     | NUMERIC(4,3)  | NOT NULL                   | 0–1                       |
| matched_by           | VARCHAR(20)   | NOT NULL DEFAULT 'RULE'    | RULE / JACCARD / TFIDF / EMBEDDING / MANUAL |
| created_at           | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                           |

- UNIQUE `(member_complaint_id)` — a complaint can only be a member of one group.
- `complaints.master_incident_id` + `is_duplicate` mirror this table for read performance.

### audit_logs

| Column     | Type          | Constraints             | Notes                      |
| ---------- | ------------- | ----------------------- | -------------------------- |
| id         | BIGSERIAL     | PK                      | append-only                |
| user_id    | UUID          | FK → users.id NULL      | NULL = system/anonymous    |
| action     | VARCHAR(60)   | NOT NULL                | COMPLAINT.CREATE, ASSIGN, ESCALATE, LOGIN... |
| entity_type| VARCHAR(40)   | NOT NULL                | complaint / user / sla_rule |
| entity_id  | VARCHAR(60)   | NOT NULL                | UUID or ticket number      |
| old_values | JSONB         | NULL                    |                            |
| new_values | JSONB         | NULL                    |                            |
| ip_address | INET          | NULL                    |                            |
| user_agent | VARCHAR(255)  | NULL                    |                            |
| created_at | TIMESTAMPTZ   | NOT NULL DEFAULT now()  |                            |

### refresh_tokens (auth support)

| Column      | Type          | Constraints                | Notes                      |
| ----------- | ------------- | -------------------------- | -------------------------- |
| id          | UUID          | PK                         |                            |
| user_id     | UUID          | FK → users.id NOT NULL     |                            |
| token_hash  | CHAR(64)      | UNIQUE NOT NULL            | sha256 of raw token        |
| expires_at  | TIMESTAMPTZ   | NOT NULL                   |                            |
| revoked_at  | TIMESTAMPTZ   | NULL                       |                            |
| created_at  | TIMESTAMPTZ   | NOT NULL DEFAULT now()    |                            |

## Enums (PostgreSQL types)

- `SMARTSTATUS` → `SUBMITTED, CLASSIFIED, ASSIGNED, IN_PROGRESS, RESOLVED, REJECTED, ESCALATED, CLOSED`
- `SMARTPRIORITY` → `LOW, MEDIUM, HIGH, CRITICAL`
- `SMARTSEVERITY` → `LOW, MEDIUM, HIGH, CRITICAL`

## Indexes & Constraints Summary

- FKs on all relationship columns (see each table).
- CHECKs: `affected_users_count >= 1`, `file_size_bytes >= 0`, `feedback_rating 1..5`, `sla resolve > 0`, `warning_at_pct 0..1`.
- Composite indexes match the hottest query patterns: status+priority, department+status, category+location, assigned_to+status, per-user notifications, SLA-due scans.
- All timestamps stored in UTC (`TIMESTAMPTZ`).

## Migrations & Seed Data

- **Alembic:** one initial migration in Phase 2 (revision `469efd093aa6` "initial_schema": enums + all tables + indexes + ticket-number trigger); every later phase adds its own revision. `alembic upgrade head` and `alembic downgrade base` both pass (verified against PostgreSQL 16 in Docker).
- **Commands** (run from `backend/`; the URL comes from `DATABASE_URL`, never hardcoded):
  - `python -m alembic upgrade head` - apply all migrations
  - `python -m alembic downgrade base` - roll back everything
  - `python -m alembic revision --autogenerate -m "<message>"` - new revision (later phases)
- **Seed data** (`app/db/seed.py`, Phase 2 framework): idempotently upserts 6 roles, 13 service departments, 13 complaint categories and the 4 priority-only SLA rules (keyed on unique codes / category+priority). One demo user per role (hashed passwords) and the Smart Engine complaint corpus are added in Phase 3+.
- **Run seed:** `python -m app.db.seed` (against a migrated database).

## Future-proofing notes

- `skills`, `priority_elements`, and audit `old_values`/`new_values` are `jsonb` because their shape evolves; every other column is strictly typed so constraints stay meaningful.
- Nothing in this schema depends on a cloud provider: the identical schema runs on local Postgres, the OCI VM, Render Postgres, Neon, or RDS.
- For Semester 2: `duplicate_groups.matched_by` already supports `TFIDF`/`EMBEDDING`; queue/table choices are unaffected by schema.