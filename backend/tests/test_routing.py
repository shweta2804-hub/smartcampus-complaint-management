"""Phase 9 tests — Routing Engine (category → department).

The routing rule is the DB-configured one: every seeded category carries a
``default_department_id`` (``app/db/seed.py``), so the engine maps a category
to its default department and falls back to the seeded General department
(``OTHER``) when there is no category. Pure-engine tests are DB-free; the
service-level test uses the seeded database.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.models.organization import ComplaintCategory
from app.services.assignment_service import route_complaint
from app.smart.routing_engine import (
    FALLBACK_DEPARTMENT_CODE,
    RULE_CATEGORY_DEFAULT,
    RULE_NO_CATEGORY_FALLBACK,
    RoutingEngine,
)
from tests.test_complaint_mgmt import cat_id

engine = RoutingEngine()


# --- pure engine tests (no database) -----------------------------------------


def test_category_routes_to_its_default_department():
    """A category routes to the department configured in the DB seed."""
    result = engine.route(category_code="IT_PORTAL", default_department_code="IT_PORTAL")
    assert result.department_code == "IT_PORTAL"
    assert result.rule == RULE_CATEGORY_DEFAULT
    assert "IT_PORTAL" in result.reason


def test_category_code_and_department_code_can_differ():
    """The mapping comes from the DB config, not from string equality."""
    result = engine.route(category_code="PROJ", default_department_code="CLASSROOM")
    assert result.department_code == "CLASSROOM"
    assert result.rule == RULE_CATEGORY_DEFAULT


def test_missing_category_falls_back_to_general():
    """No category at all → the seeded General (OTHER) department."""
    result = engine.route(category_code=None, default_department_code=None)
    assert result.department_code == FALLBACK_DEPARTMENT_CODE == "OTHER"
    assert result.rule == RULE_NO_CATEGORY_FALLBACK


def test_category_without_default_falls_back_to_general():
    """A category with no configured default also degrades to General."""
    result = engine.route(category_code="WEIRD", default_department_code=None)
    assert result.department_code == "OTHER"
    assert result.rule == RULE_NO_CATEGORY_FALLBACK
    assert "WEIRD" in result.reason


def test_routing_is_deterministic():
    """Same input → same output, every time."""
    first = engine.route(category_code="IT_PORTAL", default_department_code="IT_PORTAL")
    second = engine.route(category_code="IT_PORTAL", default_department_code="IT_PORTAL")
    assert first == second


# --- service-level routing (seeded database) ---------------------------------


def test_pbl_complaint_routes_to_pbl_management(seeded_db):
    """Mandated Phase 9 check: PBL complaint → PBL Management department."""
    category = seeded_db.get(ComplaintCategory, cat_id(seeded_db, "PBL_MANAGEMENT"))
    complaint = SimpleNamespace(category_id=category.id)  # only category_id is read

    department, rule, reason = route_complaint(seeded_db, complaint)

    assert department.code == "PBL_MANAGEMENT"
    assert rule == RULE_CATEGORY_DEFAULT
    assert reason
