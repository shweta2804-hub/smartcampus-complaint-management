"""Phase 2 DB tests: idempotent reference-data seeding (app.db.seed)."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select

from app.db.seed import run_seed
from app.models import ComplaintCategory, Department, Role, SlaRule
from app.models.enums import SmartPriority


def _counted(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_seed_populates_reference_data(db_session) -> None:
    stats = run_seed(db_session)
    db_session.flush()

    assert stats["created"]["roles"] == 6
    assert stats["created"]["departments"] == 13
    assert stats["created"]["categories"] == 13
    assert stats["created"]["sla_rules"] == 4
    assert stats["updated"] == {"roles": 0, "departments": 0, "categories": 0, "sla_rules": 0}

    assert _counted(db_session, Role) == 6
    assert _counted(db_session, Department) == 13
    assert _counted(db_session, ComplaintCategory) == 13
    assert _counted(db_session, SlaRule) == 4


def test_seed_is_idempotent(db_session) -> None:
    run_seed(db_session)
    db_session.flush()
    first = {
        "roles": _counted(db_session, Role),
        "departments": _counted(db_session, Department),
        "categories": _counted(db_session, ComplaintCategory),
        "sla_rules": _counted(db_session, SlaRule),
    }

    stats = run_seed(db_session)
    db_session.flush()

    # second pass updates everything, creates nothing
    assert stats["created"] == {"roles": 0, "departments": 0, "categories": 0, "sla_rules": 0}
    assert stats["updated"] == first
    assert _counted(db_session, Role) == first["roles"]
    assert _counted(db_session, Department) == first["departments"]
    assert _counted(db_session, ComplaintCategory) == first["categories"]
    assert _counted(db_session, SlaRule) == first["sla_rules"]


def test_seed_rows_have_expected_natural_keys(db_session) -> None:
    run_seed(db_session)
    db_session.flush()

    admin = db_session.scalar(select(Role).where(Role.code == "ADMIN"))
    assert admin is not None and admin.name == "Admin"

    it = db_session.scalar(select(Department).where(Department.code == "IT_PORTAL"))
    assert it is not None

    category = db_session.scalar(
        select(ComplaintCategory).where(ComplaintCategory.code == "CLASSROOM_MALFUNCTION")
    )
    assert category is not None
    assert category.default_department.code == "CLASSROOM_MAINTENANCE"

    critical = db_session.scalar(
        select(SlaRule).where(
            SlaRule.category_id.is_(None), SlaRule.priority == SmartPriority.CRITICAL
        )
    )
    assert critical is not None
    assert critical.resolve_within_hours == 4
    assert critical.warning_at_pct == Decimal("0.80")