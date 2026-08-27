"""Phase 2 DB tests: migration applied the full documented schema.

Covers (from the Phase 2 acceptance list): connection works, tables exist after
``alembic upgrade head``, enums/triggers/sequences exist, server-side defaults
(gen_random_uuid, now()) work, and the migration round-trips cleanly.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import text

from tests.conftest import EXPECTED_TABLES
from tests.helpers import (
    ROUNDTRIP_DATABASE_SUFFIX,
    alembic_downgrade,
    alembic_upgrade,
    database_url_with,
    ensure_database,
    public_table_names,
    reset_public_schema,
    server_reachable,
    default_database_url,
)

VALID_ENUM_LABELS: dict[str, set[str]] = {
    "smartstatus": {
        "SUBMITTED", "CLASSIFIED", "ASSIGNED", "IN_PROGRESS",
        "RESOLVED", "REJECTED", "ESCALATED", "CLOSED",
    },
    "smartpriority": {"LOW", "MEDIUM", "HIGH", "CRITICAL"},
    "smartseverity": {"LOW", "MEDIUM", "HIGH", "CRITICAL"},
}


def test_upgrade_head_creates_all_documented_tables(db_conn) -> None:
    rows = db_conn.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    ).scalars()
    missing = EXPECTED_TABLES - set(rows)
    assert not missing, f"tables missing after alembic upgrade head: {sorted(missing)}"


def test_alembic_version_is_recorded(db_conn) -> None:
    version = db_conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version is not None and version != ""


def test_postgresql_enum_types_exist_with_documented_labels(db_conn) -> None:
    rows = db_conn.execute(
        text(
            """SELECT t.typname, e.enumlabel
               FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
               WHERE t.typname IN ('smartstatus','smartpriority','smartseverity')"""
        )
    ).all()
    collected: dict[str, set[str]] = {}
    for typname, label in rows:
        collected.setdefault(typname, set()).add(label)
    assert collected == VALID_ENUM_LABELS


def test_ticket_number_sequence_and_trigger_exist(db_conn) -> None:
    trigger = db_conn.execute(
        text(
            """SELECT tgname FROM pg_trigger
               WHERE tgname = 'trg_complaints_ticket_number'"""
        )
    ).scalar()
    assert trigger == "trg_complaints_ticket_number"
    sequence = db_conn.execute(
        text(
            """SELECT relname FROM pg_class
               WHERE relname = 'ticket_number_seq' AND relkind = 'S'"""
        )
    ).scalar()
    assert sequence == "ticket_number_seq"


def test_circular_fk_departments_users_is_created(db_conn) -> None:
    fk = db_conn.execute(
        text(
            """SELECT conname FROM pg_constraint
               WHERE conname = 'fk_departments_head_user_id_users'"""
        )
    ).scalar()
    assert fk == "fk_departments_head_user_id_users"


def test_serial_columns_use_sequences(db_conn) -> None:
    roles_seq = db_conn.execute(
        text("SELECT pg_get_serial_sequence('roles', 'id')")
    ).scalar()
    audit_seq = db_conn.execute(
        text("SELECT pg_get_serial_sequence('audit_logs', 'id')")
    ).scalar()
    assert roles_seq is not None
    assert audit_seq is not None


def test_server_defaults_gen_random_uuid_and_now(db_conn) -> None:
    """DB-side defaults work without any ORM involvement."""
    role_id = db_conn.execute(
        text("INSERT INTO roles (code, name) VALUES ('DBDEFAULT', 'DB Default') RETURNING id")
    ).scalar()
    row = db_conn.execute(
        text(
            """INSERT INTO users (email, full_name, password_hash, role_id)
               VALUES ('server_default@example.com', 'Server Default', 'x', :role_id)
               RETURNING id, created_at, updated_at"""
        ),
        {"role_id": role_id},
    ).one()
    user_id, created_at, updated_at = row
    assert re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", str(user_id)
    )
    assert created_at.tzinfo is not None, "created_at must be timezone-aware TIMESTAMPTZ"
    assert updated_at.tzinfo is not None


def test_ticket_number_trigger_stamps_sc_yyyy_seq(db_conn) -> None:
    role_id = db_conn.execute(
        text("INSERT INTO roles (code, name) VALUES ('RR', 'Reporter') RETURNING id")
    ).scalar()
    dept_id = db_conn.execute(
        text("INSERT INTO departments (name, code) VALUES ('Test Dept', 'TEST') RETURNING id")
    ).scalar()
    user_id = db_conn.execute(
        text(
            """INSERT INTO users (email, full_name, password_hash, role_id)
               VALUES ('reporter_t@example.com', 'Reporter', 'x', :rid) RETURNING id"""
        ),
        {"rid": role_id},
    ).scalar()
    ticket = db_conn.execute(
        text(
            """INSERT INTO complaints (title, description, reported_by, department_id)
               VALUES ('AC not cooling', 'AC in D204 not cooling', :uid, :did)
               RETURNING ticket_number"""
        ),
        {"uid": user_id, "did": dept_id},
    ).scalar()
    assert re.fullmatch(r"SC-\d{4}-\d{6}", ticket), f"bad ticket number: {ticket}"


def test_migration_roundtrip_downgrade_base_then_upgrade_head() -> None:
    """Reproducibility: a clean DB upgrades, fully downgrades, and upgrades again."""
    base = default_database_url()
    if not server_reachable(base):
        pytest.skip("PostgreSQL not reachable — migration roundtrip skipped.")

    real_name = base.rsplit("/", 1)[-1].split("?")[0] or "smartcampus"
    roundtrip_name = real_name + ROUNDTRIP_DATABASE_SUFFIX
    url = database_url_with(roundtrip_name)
    ensure_database(base, roundtrip_name)
    reset_public_schema(url)

    # 1. apply
    alembic_upgrade(url)
    tables = public_table_names(url)
    assert EXPECTED_TABLES <= tables, "upgrade head did not create all tables"

    # 2. roll back completely
    alembic_downgrade(url, "base")
    tables = public_table_names(url)
    leftover = tables - {"alembic_version"}
    assert not leftover, f"downgrade base left tables behind: {sorted(leftover)}"

    # 3. re-apply (reproducibility)
    alembic_upgrade(url)
    tables = public_table_names(url)
    assert EXPECTED_TABLES <= tables, "second upgrade head did not recreate all tables"