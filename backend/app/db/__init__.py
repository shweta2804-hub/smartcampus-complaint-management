"""Database layer (Phase 2).

- ``base``   — SQLAlchemy declarative base + constraint naming convention.
- ``session``— engine / session factory / FastAPI dependency.
- ``seed``   — idempotent reference-data seeding (roles, departments, categories, SLA).

Everything is standard PostgreSQL only — no cloud-provider SDKs or forks.
"""