"""Phase 8 tests — Smart Priority Engine.

Covers the mandated priority scenarios: minor→LOW, normal→MEDIUM, urgent→HIGH,
safety/emergency→CRITICAL, urgency keyword contribution, category-risk impact,
case-insensitivity, no-keyword default, and threshold boundaries. The engine
is pure logic (no database), so every test is fast and deterministic.
"""

from __future__ import annotations

from app.models.enums import SmartPriority, SmartSeverity
from app.smart.priority_engine import PriorityEngine

engine = PriorityEngine()


# --- tiered priority --------------------------------------------------------


def test_minor_complaint_is_low():
    """A low-severity, no-urgency complaint about a minor topic → LOW."""
    result = engine.compute_priority(
        "Minor inconvenience",
        "The canteen menu is not what I expected today.",
        SmartSeverity.LOW,
        1,
        "CANTEEN",
    )
    assert result.priority == SmartPriority.LOW


def test_normal_broken_facility_is_medium():
    """Medium severity + standard category → MEDIUM."""
    result = engine.compute_priority(
        "Projector not working",
        "The projector in D204 is not working.",
        SmartSeverity.MEDIUM,
        1,
        "CLASSROOM_MALFUNCTION",
    )
    assert result.priority == SmartPriority.MEDIUM


def test_urgent_serious_issue_is_high():
    """High severity + urgency keywords → HIGH."""
    result = engine.compute_priority(
        "Urgent: internet down",
        "The internet is not working. This is urgent and needs immediate attention.",
        SmartSeverity.HIGH,
        5,
        "IT_PORTAL",
    )
    assert result.priority == SmartPriority.HIGH


def test_safety_emergency_is_critical():
    """CRITICAL severity + safety category + urgency → CRITICAL."""
    result = engine.compute_priority(
        "Fire in laboratory",
        "There is a fire emergency in the laboratory and chemicals are burning!",
        SmartSeverity.CRITICAL,
        50,
        "LABORATORY",
    )
    assert result.priority == SmartPriority.CRITICAL


# --- factor contribution ----------------------------------------------------


def test_urgency_keywords_increase_score():
    """The same complaint is MEDIUM without 'urgent' and HIGH with it."""
    base = engine.compute_priority(
        "wifi down",
        "The wifi is not working in the lab.",
        SmartSeverity.HIGH,
        5,
        "LABORATORY",
    )
    with_urgency = engine.compute_priority(
        "urgent wifi down",
        "The wifi is not working in the lab. Please fix urgently!",
        SmartSeverity.HIGH,
        5,
        "LABORATORY",
    )
    assert with_urgency.score > base.score


def test_category_risk_affects_score():
    """Safety-critical categories score higher than non-safety ones."""
    safety = engine.compute_priority(
        "water leak", "Water is leaking in the hostel bathroom.",
        SmartSeverity.HIGH, 1, "HOSTEL",
    )
    standard = engine.compute_priority(
        "water leak", "Water is leaking in the canteen.",
        SmartSeverity.HIGH, 1, "CANTEEN",
    )
    assert safety.score > standard.score


def test_affected_users_scale_bonus():
    """More affected users yields a higher score."""
    small = engine.compute_priority(
        "issue", "something not working", SmartSeverity.MEDIUM, 3, "IT_PORTAL"
    )
    large = engine.compute_priority(
        "issue", "something not working", SmartSeverity.MEDIUM, 150, "IT_PORTAL"
    )
    assert large.score > small.score


# --- text handling ----------------------------------------------------------


def test_case_insensitive_matching():
    """Urgency keywords are matched case-insensitively."""
    result = engine.compute_priority(
        "URGENT", "This is an EMERGENCY, please respond IMMEDIATELY.",
        SmartSeverity.MEDIUM, 1, "HOSTEL",
    )
    assert result.priority == SmartPriority.HIGH


def test_no_special_keywords_has_sensible_default():
    """A complaint with no urgency keywords still gets a sensible base priority."""
    result = engine.compute_priority(
        "light broken", "The light in room D204 is broken.",
        SmartSeverity.MEDIUM, 1, "CLASSROOM_MALFUNCTION",
    )
    assert result.priority in (SmartPriority.LOW, SmartPriority.MEDIUM)
    assert result.score > 0


# --- threshold boundaries ---------------------------------------------------


def test_threshold_low_boundary():
    """Score 0 or 1 → LOW."""
    result = engine.compute_priority(
        "issue", "minor issue", SmartSeverity.LOW, 1, None
    )
    assert result.score <= 1
    assert result.priority == SmartPriority.LOW


def test_threshold_critical_boundary():
    """Score 7+ → CRITICAL."""
    result = engine.compute_priority(
        "critical urgent emergency",
        "This is a critical emergency with fire and flooding, urgent!",
        SmartSeverity.CRITICAL,
        100,
        "HOSTEL",
    )
    assert result.score >= 7
    assert result.priority == SmartPriority.CRITICAL


# --- result structure -------------------------------------------------------


def test_result_has_explanation():
    """The result always carries a human-readable explanation string."""
    result = engine.compute_priority(
        "wifi down", "wifi not working", SmartSeverity.MEDIUM, 1, "IT_PORTAL"
    )
    assert isinstance(result.explanation, str)
    assert len(result.explanation) > 0
    assert "MEDIUM" in result.explanation or "LOW" in result.explanation


def test_score_is_sum_of_components():
    """The total score equals the sum of its parts."""
    result = engine.compute_priority(
        "urgent fire", "urgent fire in the laboratory",
        SmartSeverity.HIGH, 50, "LABORATORY",
    )
    expected = (
        result.severity_score + result.urgency_score
        + result.category_risk_score + result.scale_score
    )
    assert result.score == expected
