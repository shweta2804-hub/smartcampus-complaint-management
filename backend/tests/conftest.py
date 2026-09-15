"""Shared pytest fixtures for the Phase 2 database tests.

The session-scoped ``db_test_url`` fixture:

1. verifies the configured PostgreSQL server is reachable (otherwise every DB
   test is skipped so ``pytest`` stays green without a running database),
2. creates a dedicated test database (``<db>_test``) — never the app database,
3. resets its ``public`` schema for a clean, reproducible state,
4. runs ``alembic upgrade head`` against it.
"""

from __future__ import annotations

# --- Redis test isolation ---------------------------------------------------
# The Docker stack (api + worker, see docker-compose.yml) consumes Redis
# logical DB 0 (REDIS_URL=redis://redis:6379/0). The queue/worker/notification
# tests must stay hermetic while a live stack is running, so the *test
# process* points at logical DB 15 instead. pydantic-settings reads REDIS_URL
# once, when app.core.config is first imported — and conftest loads before any
# test module — so setting it here isolates every test from the containers.
# setdefault still honours an explicit REDIS_URL from the caller's shell.
import os

os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")

# --- Rate-limit isolation ---------------------------------------------------
# The suite makes many credential calls from one TestClient address, so the
# register/login/refresh limiter would throttle the tests themselves. It is
# switched off here (0 = disabled) and turned back on explicitly by
# tests/test_security_hardening.py, which verifies the 429 behaviour.
os.environ.setdefault("AUTH_RATE_LIMIT_PER_MINUTE", "0")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from tests.helpers import (
    alembic_upgrade,
    database_url_with,
    default_database_url,
    ensure_database,
    reset_public_schema,
    server_reachable,
)

EXPECTED_TABLES: frozenset[str] = frozenset(
    {
        "roles",
        "users",
        "departments",
        "complaint_categories",
        "complaints",
        "complaint_attachments",
        "assignment_history",
        "complaint_comments",
        "complaint_status_history",
        "sla_rules",
        "notifications",
        "duplicate_groups",
        "audit_logs",
        "refresh_tokens",
    }
)


@pytest.fixture(scope="session")
def db_test_url() -> str:
    """URL of a clean, migrated test database (skips suite if no server)."""
    base = default_database_url()
    if not server_reachable(base):
        pytest.skip(
            f"PostgreSQL not reachable at {base} — DB integration tests skipped. "
            "Start Docker (`docker compose up -d db`) and/or set TEST_DATABASE_URL."
        )

    test_name = base.split("/")[-1].split("?")[0] + "_test"
    url = database_url_with(test_name)
    ensure_database(base, test_name)
    reset_public_schema(url)
    alembic_upgrade(url)
    return url


@pytest.fixture(scope="session")
def db_engine(db_test_url: str):
    """Engine bound to the migrated test database (session-scoped)."""
    engine = create_engine(db_test_url, poolclass=NullPool)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_conn(db_engine):
    """Raw SQLAlchemy connection for direct SQL assertions."""
    with db_engine.connect() as conn:
        yield conn


@pytest.fixture()
def db_session(db_engine) -> Session:
    """Function-scoped session; every test starts clean and rolls back at the end.

    The session joins an *outer* transaction with
    ``join_transaction_mode="create_savepoint"``, so code under test may call
    ``session.commit()`` freely (the Phase 3 API endpoints do) while the whole
    thing is still undone by rolling back the outer transaction at teardown —
    no committed rows ever leak between tests.
    """
    connection = db_engine.connect()
    outer_transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        outer_transaction.rollback()
        connection.close()


@pytest.fixture()
def seeded_db(db_session: Session) -> Session:
    """Session pre-populated with reference data (roles/departments/categories/SLAs)."""
    from app.db.seed import run_seed

    run_seed(db_session)
    db_session.commit()
    return db_session


@pytest.fixture()
def client(seeded_db: Session):
    """FastAPI TestClient wired to the seeded test database."""
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app

    def _override_get_db():
        yield seeded_db

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture()
def rbac_client(seeded_db: Session):
    """TestClient over a throwaway app with role-guarded probe routes.

    Lets us exercise ``require_roles`` / ``require_authenticated_user`` through
    real HTTP semantics (401 vs 403) without polluting shipped routers.
    """
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    from app.api.v1.dependencies import require_authenticated_user, require_roles
    from app.core import permissions
    from app.db.session import get_db

    probe_app = FastAPI()

    @probe_app.get("/any-authenticated")
    def any_authenticated(current_user=Depends(require_authenticated_user)):
        return {"role": current_user.role.code}

    @probe_app.get("/staff-or-head")
    def staff_or_head(current_user=Depends(require_roles(permissions.STAFF, permissions.DEPARTMENT_HEAD))):
        return {"role": current_user.role.code}

    @probe_app.get("/admin-only")
    def admin_only(current_user=Depends(require_roles(permissions.ADMIN))):
        return {"role": current_user.role.code}

    def _override_get_db():
        yield seeded_db

    probe_app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(probe_app) as test_client:
            yield test_client
    finally:
        probe_app.dependency_overrides.pop(get_db, None)