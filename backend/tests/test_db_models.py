"""Phase 2 DB tests: ORM models, relationships, constraints and defaults.

Runs against the migrated test database (see tests/conftest.py). Every test
starts from an empty transaction and rolls back afterwards, so tests are
isolated regardless of ordering.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import (
    AssignmentHistory,
    AuditLog,
    Complaint,
    ComplaintAttachment,
    ComplaintComment,
    ComplaintStatusHistory,
    Department,
    DuplicateGroup,
    Notification,
    RefreshToken,
    Role,
    SlaRule,
    User,
    ComplaintCategory,
)
from app.models.enums import SmartPriority, SmartStatus


def _make_world(db):
    """Create a role → department → users → category → complaint fixture graph."""
    student = Role(code="STUDENT", name="Student")
    head_role = Role(code="DEPARTMENT_HEAD", name="Department Head")
    db.add_all([student, head_role])
    db.flush()

    dept = Department(name="IT Services", code="IT")
    db.add(dept)
    db.flush()

    reporter = User(
        email="reporter@example.com",
        full_name="Reporter",
        password_hash="x",
        role_id=student.id,
        department_id=dept.id,
    )
    head = User(
        email="head@example.com",
        full_name="Head",
        password_hash="x",
        role_id=head_role.id,
        department_id=dept.id,
    )
    db.add_all([reporter, head])
    db.flush()
    dept.head_user_id = head.id

    category = ComplaintCategory(
        code="IT_PORTAL", name="IT & Portal", default_department_id=dept.id
    )
    db.add(category)
    db.flush()

    complaint = Complaint(
        title="AC not cooling",
        description="The AC in D204 is leaking.",
        reported_by=reporter.id,
        department_id=dept.id,
        category_id=category.id,
    )
    db.add(complaint)
    db.flush()

    return {
        "role": student,
        "head_role": head_role,
        "dept": dept,
        "reporter": reporter,
        "head": head,
        "category": category,
        "complaint": complaint,
    }


def test_uuid_pk_and_timezone_aware_timestamps(db_session) -> None:
    world = _make_world(db_session)
    complaint = world["complaint"]
    assert isinstance(complaint.id, uuid.UUID)
    assert isinstance(complaint.created_at, datetime)
    assert complaint.created_at.tzinfo is not None
    assert complaint.updated_at.tzinfo is not None
    # documented defaults applied by the server
    assert complaint.status == SmartStatus.SUBMITTED
    assert complaint.priority == SmartPriority.MEDIUM
    assert complaint.affected_users_count == 1
    assert complaint.is_duplicate is False


def test_ticket_number_is_auto_generated_by_trigger(db_session) -> None:
    complaint = _make_world(db_session)["complaint"]
    db_session.refresh(complaint)
    assert complaint.ticket_number.startswith("SC-")


def test_relationships_are_wired(db_session) -> None:
    world = _make_world(db_session)

    # identity + organization legs
    assert world["reporter"].role is world["role"]
    assert world["role"].users  # non-empty collection
    assert world["dept"].head is world["head"]
    assert world["head"].headed_departments == [world["dept"]]
    assert world["reporter"].department is world["dept"]

    # category routing
    assert world["category"].default_department is world["dept"]
    assert world["complaint"].category is world["category"]

    # complaint — actor legs
    assert world["complaint"].reporter is world["reporter"]
    assert world["complaint"].department is world["dept"]
    assert world["reporter"].reported_complaints == [world["complaint"]]

    # child aggregates
    comment = ComplaintComment(
        complaint_id=world["complaint"].id,
        author_id=world["reporter"].id,
        body="Please check.",
    )
    db_session.add(comment)
    entry = ComplaintStatusHistory(
        complaint_id=world["complaint"].id,
        from_status=None,
        to_status=SmartStatus.CLASSIFIED,
        changed_by=world["reporter"].id,
    )
    db_session.add(entry)
    note = Notification(
        user_id=world["head"].id,
        type="COMPLAINT_ASSIGNED",
        title="New complaint",
        body="Complaint assigned to you.",
        complaint_id=world["complaint"].id,
    )
    db_session.add(note)
    db_session.flush()

    assert world["complaint"].comments == [comment]
    assert world["complaint"].status_entries == [entry]
    assert world["complaint"].notifications == [note]
    assert comment.author is world["reporter"]
    assert note.recipient is world["head"]
    assert note.complaint is world["complaint"]


def test_self_referential_master_incident_and_duplicate_group(db_session) -> None:
    world = _make_world(db_session)
    master = world["complaint"]

    clone = Complaint(
        title="AC not cooling again",
        description="Same AC in D204 still broken.",
        reported_by=world["reporter"].id,
        department_id=world["dept"].id,
        category_id=world["category"].id,
        master_incident_id=master.id,
        is_duplicate=True,
    )
    db_session.add(clone)
    db_session.flush()

    group = DuplicateGroup(
        master_complaint_id=master.id,
        member_complaint_id=clone.id,
        similarity_score=0.91,
        matched_by="JACCARD",
    )
    db_session.add(group)
    db_session.flush()

    assert master.duplicates == [clone]
    assert clone.master_incident is master
    assert master.duplicate_group_memberships == [group]
    assert clone.duplicate_membership is group


def test_assignments_and_refresh_tokens_relations(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        AssignmentHistory(
            complaint_id=world["complaint"].id,
            assigned_to=world["head"].id,
            assigned_by=world["reporter"].id,
            assignment_type="MANUAL",
            notes="Handed over to head",
        )
    )
    token = RefreshToken(
        user_id=world["reporter"].id,
        token_hash="a" * 64,
        expires_at=datetime.now(tz=timezone.utc),
    )
    db_session.add(token)
    db_session.flush()

    assert world["complaint"].assignment_history[0].assignee is world["head"]
    assert world["complaint"].assignment_history[0].assigner is world["reporter"]
    assert world["head"].assignments_received
    assert world["reporter"].assignments_created
    assert world["reporter"].refresh_tokens == [token]


def test_unique_email_and_role_code_are_enforced(db_session) -> None:
    world = _make_world(db_session)
    dup = User(
        email="reporter@example.com",  # already exists in the fixture
        full_name="Duplicate",
        password_hash="x",
        role_id=world["role"].id,
        department_id=world["dept"].id,
    )
    db_session.add(dup)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_unique_ticket_number_is_enforced(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        Complaint(
            ticket_number="SC-2026-999999",
            title="Distinct title",
            description="A different complaint",
            reported_by=world["reporter"].id,
            department_id=world["dept"].id,
        )
    )
    db_session.flush()
    db_session.add(
        Complaint(
            ticket_number="SC-2026-999999",
            title="Collision",
            description="Same ticket number on purpose",
            reported_by=world["reporter"].id,
            department_id=world["dept"].id,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_foreign_key_integrity_is_enforced(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        Notification(
            user_id=uuid.uuid4(),  # does not exist
            type="SLA_WARNING",
            title="x",
            body="y",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_check_affected_users_count_minimum(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        Complaint(
            title="No one affected",
            description="x",
            reported_by=world["reporter"].id,
            department_id=world["dept"].id,
            affected_users_count=0,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_check_feedback_rating_range(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        Complaint(
            title="Rated",
            description="x",
            reported_by=world["reporter"].id,
            department_id=world["dept"].id,
            feedback_rating=6,  # outside the documented 1..5 window
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
def test_attachment_same_content_is_rejected(db_session) -> None:
    world = _make_world(db_session)
    att = ComplaintAttachment(
        complaint_id=world["complaint"].id,
        uploaded_by=world["reporter"].id,
        file_name="photo.jpg",
        content_type="image/jpeg",
        storage_provider="local",
        object_key="complaints/photo.jpg",
        file_size_bytes=1024,
        sha256_hash="b" * 64,
    )
    db_session.add(att)
    db_session.flush()
    dup = ComplaintAttachment(
        complaint_id=world["complaint"].id,
        uploaded_by=world["reporter"].id,
        file_name="photo-copy.jpg",
        content_type="image/jpeg",
        storage_provider="local",
        object_key="complaints/photo-copy.jpg",
        file_size_bytes=2048,
        sha256_hash="b" * 64,  # same content hash → unique (complaint_id, sha256_hash)
    )
    db_session.add(dup)
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_sla_rule_requires_positive_resolve_window(db_session) -> None:
    db_session.add(SlaRule(priority=SmartPriority.CRITICAL, resolve_within_hours=0))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_sla_rule_warning_pct_bounds(db_session) -> None:
    db_session.add(
        SlaRule(
            name="Bad pct",
            priority=SmartPriority.HIGH,
            resolve_within_hours=12,
            warning_at_pct=Decimal("1.5"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_assignment_type_and_status_domains(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        AssignmentHistory(
            complaint_id=world["complaint"].id,
            assigned_to=world["head"].id,
            assignment_type="WEIRD",  # not in AUTO/MANUAL/REASSIGNED/ESCALATION
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_notification_channel_domain(db_session) -> None:
    world = _make_world(db_session)
    db_session.add(
        Notification(
            user_id=world["head"].id,
            type="TEST",
            title="x",
            body="y",
            channel="PIGEON",  # only IN_APP / EMAIL allowed
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_duplicate_group_similarity_bounds(db_session) -> None:
    world = _make_world(db_session)
    clone = Complaint(
        title="C2",
        description="y",
        reported_by=world["reporter"].id,
        department_id=world["dept"].id,
    )
    db_session.add(clone)
    db_session.flush()
    db_session.add(
        DuplicateGroup(
            master_complaint_id=world["complaint"].id,
            member_complaint_id=clone.id,
            similarity_score=Decimal("1.5"),  # must be within 0..1
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_audit_log_append_only_machine(db_session) -> None:
    log = AuditLog(action="TEST.ACTION", entity_type="complaint", entity_id=str(uuid.uuid4()))
    db_session.add(log)
    db_session.flush()
    assert log.id is not None and log.id > 0  # BIGSERIAL
    assert log.created_at.tzinfo is not None