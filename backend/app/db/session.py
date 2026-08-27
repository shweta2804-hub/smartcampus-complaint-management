"""Engine, session factory, and FastAPI dependency.

``DATABASE_URL`` comes entirely from ``app.core.config.settings`` (i.e. from
environment variables / ``.env``). The URL is a standard
``postgresql+psycopg://`` DSN so the identical code runs against local Docker
PostgreSQL, Oracle Cloud, AWS RDS, Render, Neon, ... — never a
cloud-provider-specific library.
"""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine: Engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    # Conservative defaults for a two-process (api + worker) modular monolith.
    pool_size=5,
    max_overflow=10,
    pool_recycle=1800,
)

SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session (see ARCHITECTURE)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()