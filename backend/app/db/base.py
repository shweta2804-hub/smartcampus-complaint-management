"""SQLAlchemy declarative base for the SmartCampus schema.

The naming convention is important: it makes every index/constraint name in
PostgreSQL deterministic (`ix_*`, `uq_*`, `ck_*`, `fk_*`, `pk_*`). Alembic
autogenerate in later phases can therefore detect renames cleanly and the
generated DDL is stable and reviewable.
"""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base shared by every ORM model.

    ``metadata`` carries the naming convention so that DDL emitted by
    ``create_all`` and by Alembic use the same constraint names.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)