"""Phase 7 tests — Smart Complaint Classification.

Covers the mandated classification scenarios: network/WiFi, electrical,
plumbing/water, case-insensitive matching, text normalization, ambiguous/mixed
complaints, no-match input, and confidence-score behaviour. The classifier is
pure logic (no database), so every test is fast and deterministic.
"""

from __future__ import annotations

from app.smart.rule_based_classifier import RuleBasedClassifier
from app.utils.text import normalize, tokenize

# A single shared classifier instance — rules are loaded once and cached.
classifier = RuleBasedClassifier()


# --- keyword-driven category prediction --------------------------------------


def test_classify_network_wifi_complaint():
    """A WiFi complaint maps to the IT_PORTAL category."""
    result = classifier.classify(
        "WiFi down in hostel",
        "The wifi is not working in my hostel room since morning.",
    )
    assert result.category_code == "IT_PORTAL"
    assert "wifi" in result.matched_keywords
    assert result.confidence > 0.0


def test_classify_electrical_complaint():
    """A voltage/circuit complaint maps to the LABORATORY category."""
    result = classifier.classify(
        "Voltage issue in lab",
        "There is a voltage fluctuation and the circuit is broken.",
    )
    assert result.category_code == "LABORATORY"
    assert "voltage" in result.matched_keywords


def test_classify_plumbing_water_complaint():
    """A water-leak complaint maps to the HOSTEL category."""
    result = classifier.classify(
        "Water leakage in bathroom",
        "The water is leaking from the bathroom tap and the pipe is broken.",
    )
    assert result.category_code == "HOSTEL"
    assert "water" in result.matched_keywords


# --- text normalisation and case handling ------------------------------------


def test_case_insensitive_matching():
    """Classification is case-insensitive — uppercase input still matches."""
    lower = classifier.classify("wifi not working", "the internet is down")
    upper = classifier.classify("WIFI NOT WORKING", "THE INTERNET IS DOWN")
    assert lower.category_code == upper.category_code == "IT_PORTAL"


def test_text_normalization_lowercase():
    """normalize() lowercases text."""
    assert normalize("WiFi Is DOWN") == "wifi is down"


def test_text_normalization_collapses_whitespace():
    """normalize() collapses runs of whitespace into a single space."""
    assert normalize("  wifi    is   down  ") == "wifi is down"


def test_tokenize_splits_on_non_word_chars():
    """tokenize() splits on non-letter/digit/hyphen characters."""
    assert tokenize("wifi, internet; network!") == ["wifi", "internet", "network"]


# --- ambiguous / no-match handling -------------------------------------------


def test_ambiguous_mixed_complaint_still_picks_a_winner():
    """A mixed complaint (both network and water) still returns one winner."""
    result = classifier.classify(
        "Mixed issue",
        "The wifi is down and water is leaking from the bathroom tap.",
    )
    # Either category may win depending on keyword counts — the point is that
    # exactly *one* winner is chosen deterministically and confidence is valid.
    assert result.category_code in {"IT_PORTAL", "HOSTEL"}
    assert 0.0 < result.confidence <= 1.0


def test_no_matching_keywords_returns_none_category():
    """A complaint with no category keywords returns None and zero confidence."""
    result = classifier.classify(
        "Random rambling",
        "I am very happy with the campus and everything is wonderful.",
    )
    assert result.category_code is None
    assert result.confidence == 0.0


# --- confidence score --------------------------------------------------------


def test_confidence_between_zero_and_one():
    """Confidence is always in the [0, 1] range."""
    result = classifier.classify(
        "Projector not working",
        "The projector in classroom D204 is not working and the AC is broken.",
    )
    assert 0.0 <= result.confidence <= 1.0


def test_confidence_higher_for_keyword_rich_complaint():
    """A keyword-rich complaint scores higher confidence than a sparse one."""
    sparse = classifier.classify("Help", "Something is not working.")
    rich = classifier.classify(
        "wifi internet network server",
        "the wifi internet network server are all down in the lab",
    )
    assert rich.confidence > sparse.confidence


# --- issue / location extraction ---------------------------------------------


def test_extract_issue_noun():
    """The issue extractor pulls the noun before 'is not working'."""
    result = classifier.classify("WiFi down", "The wifi is not working.")
    assert result.issue == "wifi"


def test_extract_location_room_number():
    """The location extractor captures a room number like D204."""
    result = classifier.classify(
        "Projector broken",
        "The projector in room D204 is broken.",
    )
    assert result.location is not None
    assert "d204" in result.location.lower()
