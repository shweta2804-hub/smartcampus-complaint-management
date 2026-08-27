"""Shared pytest fixtures for the Phase 2 database tests.

The session-scoped ``db_test_url`` fixture:

1. verifies the configured PostgreSQL server is reachable (otherwise every DB
   test is skipped so ``pytest`` stays green without a running database),
2. creates a dedicated test database (``<db>_test``) — never the app database,
3. resets its ``public`` schema for a clean, reproducible state,
4. runs ``alembic upgrade head`` against it.
"""

from __future__ import annotations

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
    ``session.commit()`` freely while the whole thing is still undone by
    rolling back the outer transaction at teardown —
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