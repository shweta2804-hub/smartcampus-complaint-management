"""Phase 10 tests — duplicate complaint detection.

Covers the mandated matrix: clearly duplicate / clearly different complaints,
threshold behaviour, same-category candidate scoping, no existing complaints,
empty or stopword-only text, terminal complaints being ignored, authentication
on the preview endpoint, and the gap-filler integration in POST /complaints
(flag + master incident + duplicate_groups row — creation is never blocked).
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models.complaint import Complaint, DuplicateGroup
from app.smart.duplicate_detector import STOPWORDS, DuplicateDetector, jaccard
from tests.helpers import auth_header
from tests.test_complaint_mgmt import (
    cat_id,
    create_payload,
    dept_id,
    make_fast_user,
    user_token,
)

CP = "/api/v1/complaints"
DP = "/api/v1/smart/duplicate"

WIFI = {
    "title": "WiFi is not working in hostel D204",
    "description": "The wifi in hostel room D204 has been down since morning.",
}


# --- pure similarity helpers (no database) ------------------------------------


def test_jaccard_identical_tokens_is_one():
    """Identical token sets have similarity 1.0."""
    tokens = {"wifi", "hostel", "down"}
    assert jaccard(tokens, set(tokens)) == 1.0


def test_jaccard_disjoint_tokens_is_zero():
    """Completely different token sets have similarity 0.0."""
    assert jaccard({"wifi", "router"}, {"water", "tap"}) == 0.0


def test_jaccard_empty_token_set_is_zero():
    """An empty side yields 0.0 instead of a ZeroDivisionError."""
    assert jaccard(set(), {"wifi"}) == 0.0
    assert jaccard(set(), set()) == 0.0


def test_stopwords_and_single_chars_are_dropped():
    """De-noising removes common words and single characters."""
    tokens = DuplicateDetector._meaningful_tokens("The wifi is not working, a C lab!")
    assert "the" not in tokens and "is" not in tokens and "not" not in tokens
    assert "a" not in tokens and "c" not in tokens
    assert {"wifi", "working", "lab"} <= tokens


def test_stopwords_do_not_inflate_similarity():
    """Two complaints sharing ONLY stopwords look completely different."""
    assert jaccard({"the", "is", "not"} - STOPWORDS, {"the", "is"}) == 0.0


# --- engine behaviour against the seeded database -----------------------------


def _add_complaint(session, reporter, *, title, description, category_id, status=None):
    """Insert one complaint row directly (defaults cover priority/severity)."""
    from app.models.enums import SmartStatus

    complaint = Complaint(
        title=title,
        description=description,
        reported_by=reporter.id,
        department_id=dept_id(session),
        category_id=category_id,
    )
    if status is not None:
        complaint.status = status
    session.add(complaint)
    session.flush()
    return complaint


def test_clear_duplicate_is_flagged(seeded_db):
    """A near-identical active complaint is detected as the master."""
    reporter = make_fast_user(seeded_db, email="dup-reporter@campus.edu")
    master = _add_complaint(
        seeded_db,
        reporter,
        title=WIFI["title"],
        description=WIFI["description"],
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    result = DuplicateDetector().detect(
        seeded_db,
        title="WiFi is not working in hostel D204!",
        description="The wifi in hostel room D204 has been down since morning.",
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    assert result.is_duplicate is True
    assert result.matched_complaint_id == master.id
    assert result.similarity_score >= 0.55
    assert master.ticket_number in result.reason


def test_clearly_different_complaint_is_not_flagged(seeded_db):
    """Unrelated text stays below the threshold."""
    reporter = make_fast_user(seeded_db, email="diff-reporter@campus.edu")
    _add_complaint(
        seeded_db,
        reporter,
        title="WiFi is not working in hostel D204",
        description="The wifi in hostel room D204 has been down since morning.",
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    result = DuplicateDetector().detect(
        seeded_db,
        title="Canteen food quality",
        description="The canteen serves stale food and the plates are dirty.",
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    assert result.is_duplicate is False
    assert result.matched_complaint_id is None


def test_partial_overlap_below_threshold_is_not_duplicate(seeded_db):
    """Some overlap but under the threshold → not a duplicate."""
    reporter = make_fast_user(seeded_db, email="partial-reporter@campus.edu")
    _add_complaint(
        seeded_db,
        reporter,
        title="WiFi is not working in hostel D204",
        description="The wifi in hostel room D204 has been down since morning.",
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    result = DuplicateDetector(threshold=0.99).detect(  # extreme threshold
        seeded_db,
        title="WiFi router blinking red in library",
        description="Library wifi keeps disconnecting on every laptop.",
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    assert result.is_duplicate is False
    assert 0.0 < result.similarity_score < 0.99


def test_terminal_complaints_are_ignored(seeded_db):
    """A RESOLVED complaint with identical text is not a duplicate source."""
    from app.models.enums import SmartStatus

    reporter = make_fast_user(seeded_db, email="resolved-reporter@campus.edu")
    _add_complaint(
        seeded_db,
        reporter,
        title=WIFI["title"],
        description=WIFI["description"],
        category_id=cat_id(seeded_db, "IT_PORTAL"),
        status=SmartStatus.RESOLVED,
    )
    result = DuplicateDetector().detect(
        seeded_db,
        title=WIFI["title"],
        description=WIFI["description"],
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    assert result.is_duplicate is False
    assert "No existing non-terminal complaint" in result.reason


def test_same_category_candidates_are_preferred(seeded_db):
    """With a category known, complaints from other categories are not used."""
    reporter = make_fast_user(seeded_db, email="scope-reporter@campus.edu")
    _add_complaint(
        seeded_db,
        reporter,
        title=WIFI["title"],
        description=WIFI["description"],
        category_id=cat_id(seeded_db, "HOSTEL"),  # different category
    )
    scoped = DuplicateDetector().detect(
        seeded_db,
        title=WIFI["title"],
        description=WIFI["description"],
        category_id=cat_id(seeded_db, "IT_PORTAL"),  # only IT_PORTAL candidates
    )
    assert scoped.is_duplicate is False  # the HOSTEL complaint was out of scope
    unscoped = DuplicateDetector().detect(
        seeded_db, title=WIFI["title"], description=WIFI["description"]
    )
    assert unscoped.is_duplicate is True  # without a category it is found


def test_complaint_never_matches_itself(seeded_db):
    """exclude_complaint_id prevents self-matching on re-analysis."""
    reporter = make_fast_user(seeded_db, email="self-reporter@campus.edu")
    complaint = _add_complaint(
        seeded_db,
        reporter,
        title=WIFI["title"],
        description=WIFI["description"],
        category_id=cat_id(seeded_db, "IT_PORTAL"),
    )
    result = DuplicateDetector().detect(
        seeded_db,
        title=complaint.title,
        description=complaint.description,
        exclude_complaint_id=complaint.id,
    )
    assert result.is_duplicate is False


def test_no_existing_complaints_is_safe(seeded_db):
    """An empty complaint table simply means 'no duplicate'."""
    make_fast_user(seeded_db, email="empty-reporter@campus.edu")
    result = DuplicateDetector().detect(
        seeded_db, title=WIFI["title"], description=WIFI["description"]
    )
    assert result.is_duplicate is False
    assert result.similarity_score == 0.0
    assert result.matched_complaint_id is None


def test_empty_or_stopword_only_text_is_safe(seeded_db):
    """Text without any meaningful tokens short-circuits safely."""
    result = DuplicateDetector().detect(
        seeded_db, title="!!! ???", description="the a an and or"
    )
    assert result.is_duplicate is False
    assert "Nothing meaningful" in result.reason


# --- API: preview endpoint + create integration --------------------------------


def _student_token(seeded_db, email: str) -> str:
    user = make_fast_user(seeded_db, email=email)
    return user_token(seeded_db, user)


def test_duplicate_preview_requires_authentication(client):
    assert client.post(DP, json={**WIFI}).status_code == 401


def test_duplicate_preview_flags_existing_complaint(client, seeded_db):
    """POST /smart/duplicate reports the match without persisting anything."""
    token = _student_token(seeded_db, "preview-student@campus.edu")
    created = client.post(
        CP, json=create_payload(seeded_db, **WIFI), headers=auth_header(token)
    )
    assert created.status_code == 201, created.text

    preview = client.post(DP, json={**WIFI}, headers=auth_header(token))
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["is_duplicate"] is True
    assert body["matched_complaint_id"] == created.json()["id"]
    assert body["similarity_score"] >= 0.55


def test_create_flags_duplicate_and_writes_group(client, seeded_db):
    """Second identical complaint: 201 (never blocked) + flag + master + group."""
    token = _student_token(seeded_db, "dup-student@campus.edu")
    first = client.post(
        CP, json=create_payload(seeded_db, **WIFI), headers=auth_header(token)
    )
    assert first.status_code == 201, first.text

    second = client.post(
        CP, json=create_payload(seeded_db, **WIFI), headers=auth_header(token)
    )
    assert second.status_code == 201, second.text  # duplicates do NOT block
    body = second.json()
    assert body["is_duplicate"] is True
    assert body["master_incident_id"] == first.json()["id"]

    group = seeded_db.scalar(
        select(DuplicateGroup).where(
            DuplicateGroup.member_complaint_id == uuid.UUID(body["id"])
        )
    )
    assert group is not None
    assert str(group.master_complaint_id) == body["master_incident_id"]
    assert group.matched_by == "JACCARD"
    assert float(group.similarity_score) >= 0.55


def test_create_without_duplicate_stays_clean(client, seeded_db):
    """A normal complaint is not flagged and no group row is written."""
    token = _student_token(seeded_db, "clean-student@campus.edu")
    response = client.post(
        CP,
        json=create_payload(
            seeded_db,
            title="Projector missing from D204",
            description="The projector of laboratory D204 was taken away.",
        ),
        headers=auth_header(token),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["is_duplicate"] is False
    assert body["master_incident_id"] is None
    assert (
        seeded_db.scalar(
            select(DuplicateGroup).where(
                DuplicateGroup.member_complaint_id == uuid.UUID(body["id"])
            )
        )
        is None
    )


def test_duplicate_creation_is_audited(client, seeded_db):
    """The COMPLAINT.CREATE audit row records the master-incident link."""
    from app.models.audit import AuditLog

    token = _student_token(seeded_db, "audit-student@campus.edu")
    first = client.post(
        CP, json=create_payload(seeded_db, **WIFI), headers=auth_header(token)
    ).json()
    second = client.post(
        CP, json=create_payload(seeded_db, **WIFI), headers=auth_header(token)
    ).json()

    audit = seeded_db.scalar(
        select(AuditLog).where(
            AuditLog.action == "COMPLAINT.CREATE",
            AuditLog.entity_id == second["id"],  # entity_id is stored as text
        )
    )
    assert audit is not None
    assert audit.new_values["duplicate_of"] == first["id"]
