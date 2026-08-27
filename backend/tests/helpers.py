"""Shared helpers for the Phase 2 database integration tests.

Everything is driven by ``TEST_DATABASE_URL`` → ``DATABASE_URL`` →
a localhost default, so tests target whatever standard PostgreSQL is running
(locally, in Docker, or on a cloud provider) without changing the code.
"""

from __future__ import annotations

import os
import pathlib

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"

# Test databases are derived from the configured database name + suffix so the
# real data is never touched by pytest.
TEST_DATABASE_SUFFIX = "_test"
ROUNDTRIP_DATABASE_SUFFIX = "_roundtrip_test"


def default_database_url() -> str:
    """Resolve the base server URL (env override → env → documented local default)."""
    return os.environ.get(
        "TEST_DATABASE_URL",
        os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://smartcampus:smartcampus@localhost:5432/smartcampus",
        ),
    )


def server_reachable(url: str) -> bool:
    """True if we can open a connection and run ``SELECT 1`` on the server."""
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return False
    finally:
        engine.dispose()
    return True


def database_url_with(name: str) -> str:
    base = make_url(default_database_url())
    return base.set(database=name).render_as_string(hide_password=False)


def ensure_database(base_url: str, db_name: str) -> None:
    """Create ``db_name`` on the server if it does not already exist."""
    engine = create_engine(base_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": db_name}
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        engine.dispose()


def reset_public_schema(url: str) -> None:
    """Drop and recreate the public schema (fresh-database reproducibility)."""
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()


def public_table_names(url: str) -> set[str]:
    """Names of non-system tables in the ``public`` schema of ``url``."""
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).scalars()
            return set(rows)
    finally:
        engine.dispose()


def alembic_upgrade(url: str, revision: str = "head") -> None:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, revision)


def alembic_downgrade(url: str, revision: str = "base") -> None:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(cfg, revision)


# --- Phase 3 helpers ---------------------------------------------------------


def make_user(
    session,
    *,
    email: str,
    password: str = "Passw0rd!",
    role_code: str = "STUDENT",
    department_code: str | None = None,
    is_active: bool = True,
):
    """Create a user directly via the ORM (fast path for RBAC/status tests)."""
    from sqlalchemy import select

    from app.core.security import hash_password
    from app.models.identity import Role, User
    from app.models.organization import Department

    role = session.scalar(select(Role).where(Role.code == role_code))
    department = (
        session.scalar(select(Department).where(Department.code == department_code))
        if department_code
        else None
    )
    user = User(
        email=email.lower(),
        full_name=f"Test User ({role_code})",
        password_hash=hash_password(password),
        role_id=role.id,
        department_id=department.id if department is not None else None,
        is_active=is_active,
    )
    session.add(user)
    session.commit()
    return user


def auth_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def register_and_login(client, *, email: str, password: str = "Sup3rSecret", **extra) -> dict:
    """Register (idempotent-ish: ignore 409) then log in; returns token payload."""
    payload = {"full_name": f"User {email}", "email": email, "password": password, **extra}
    client.post("/api/v1/auth/register", json=payload)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()