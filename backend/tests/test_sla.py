"""Phase 11 tests - SLA + Escalation service + API."""

from __future__ import annotations

import pytest
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.complaint import Complaint, ComplaintStatusHistory, AssignmentHistory
from app.models.enums import SmartPriority, SmartStatus
from app.models.identity import User, Role
from app.models.sla import SlaRule
from app.schemas.sla import SlaState
from app.services.sla_service import (
    apply_sla_to_complaint,
    calculate_escalate_at,
    calculate_sla_due_at,
    calculate_warning_at,
    escalate_complaint,
    evaluate_complaint,
    is_escalation_due,
    run_escalation_pass,
    select_sla_rule,
)
from tests.helpers import auth_header
from tests.test_complaint_mgmt import (
    cat_id,
    create_complaint,
    dept_id,
    make_fast_user,
    user_token,
)

COMP_BASE = '/api/v1/complaints'
SLA_RULES = '/api/v1/sla-rules'
UTC = timezone.utc


# ---------------- helpers ----------------


def staff_role_id(db):
    return db.scalar(select(Role.id).where(Role.code == 'STAFF'))


def make_rule(db, *, name, priority: SmartPriority, hours: str,
              category_id=None, escalate_after_hours=None,
              escalation_target_role_id=None, warning_at_pct=Decimal('0.80'),
              is_active=True):
    rule = SlaRule(
        name=name,
        category_id=category_id,
        priority=priority,
        resolve_within_hours=Decimal(hours),
        escalate_after_hours=escalate_after_hours,
        escalation_target_role_id=escalation_target_role_id,
        warning_at_pct=warning_at_pct,
        is_active=is_active,
    )
    db.add(rule)
    db.flush()
    return rule


def make_student_complaint(client, seeded_db, email, *, priority=None):
    student = make_fast_user(seeded_db, email=email)
    token = user_token(seeded_db, student)
    body = create_complaint(client, token, seeded_db, priority=priority)
    complaint = seeded_db.get(Complaint, body['id'])
    return complaint, token


# ---------------- pure: deadline math ----------------


class TestDeadlineMath:
    def test_due_at_is_start_plus_resolve_window(self):
        start = datetime(2026, 9, 11, 8, 0, tzinfo=UTC)
        assert calculate_sla_due_at(start, Decimal('4')) == start + timedelta(hours=4)

    def test_due_at_treats_naive_as_utc(self):
        due = calculate_sla_due_at(datetime(2026, 9, 11, 8, 0), Decimal('24'))
        assert due.tzinfo is not None
        assert due == datetime(2026, 9, 12, 8, 0, tzinfo=UTC)

    def test_warning_at_is_start_plus_pct(self):
        start = datetime(2026, 9, 11, 0, 0, tzinfo=UTC)
        w = calculate_warning_at(start, Decimal('24'), Decimal('0.80'))
        assert w == start + timedelta(hours=19.2)

    def test_escalate_at_none_without_window(self):
        start = datetime(2026, 9, 11, 0, 0, tzinfo=UTC)
        assert calculate_escalate_at(start, None) is None
        assert calculate_escalate_at(start, Decimal('2')) == start + timedelta(hours=2)


# ---------------- pure: rule selection ----------------


class TestRuleSelection:
    def test_category_plus_priority_beats_default(self, seeded_db):
        cat = cat_id(seeded_db, 'IT_PORTAL')
        specific = make_rule(seeded_db, name='IT crit', priority=SmartPriority.CRITICAL,
                             hours='2', category_id=cat)
        rule = select_sla_rule(seeded_db, category_id=cat, priority=SmartPriority.CRITICAL)
        assert rule is specific

    def test_category_rule_beats_priority_default(self, seeded_db):
        cat = cat_id(seeded_db, 'IT_PORTAL')
        cat_rule = make_rule(seeded_db, name='IT any', priority=SmartPriority.LOW,
                             hours='10', category_id=cat)
        rule = select_sla_rule(seeded_db, category_id=cat, priority=SmartPriority.HIGH)
        assert rule is cat_rule

    def test_fallback_to_priority_default(self, seeded_db):
        rule = select_sla_rule(seeded_db, category_id=cat_id(seeded_db, 'IT_PORTAL'),
                               priority=SmartPriority.MEDIUM)
        assert rule is not None
        assert rule.category_id is None
        assert rule.priority is SmartPriority.MEDIUM
        assert float(rule.resolve_within_hours) == 24.0

    def test_no_match_returns_none(self, seeded_db):
        # Deactivate all seeded rules to test the "no match" case
        for r in seeded_db.scalars(select(SlaRule)).all():
            r.is_active = False
        seeded_db.flush()
        assert select_sla_rule(seeded_db, category_id=None,
                               priority=SmartPriority.LOW) is None

    def test_select_priority_only_default(self, seeded_db):
        rule = select_sla_rule(seeded_db, category_id=None, priority=SmartPriority.HIGH)
        assert rule is not None
        assert rule.name == 'HIGH default'
        assert rule.priority is SmartPriority.HIGH
        assert float(rule.resolve_within_hours) == 12.0

    def test_inactive_rules_skipped(self, seeded_db):
        for r in seeded_db.scalars(select(SlaRule)).all():
            r.is_active = False
        seeded_db.flush()
        assert select_sla_rule(seeded_db, category_id=None,
                               priority=SmartPriority.MEDIUM) is None

    def test_inactive_specific_falls_back_to_active_default(self, seeded_db):
        cat = cat_id(seeded_db, 'IT_PORTAL')
        make_rule(seeded_db, name='IT MEDIUM off', priority=SmartPriority.MEDIUM,
                  hours='1', category_id=cat, is_active=False)
        rule = select_sla_rule(seeded_db, category_id=cat, priority=SmartPriority.MEDIUM)
        assert rule is not None
        assert rule.category_id is None


# ---------------- SLA stamping on creation ----------------


class TestApplySlaToComplaint:
    def test_create_stamps_sla_rule_and_due_at(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.create@test.com')
        assert complaint.sla_rule_id is not None
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        assert rule.name == 'MEDIUM default'
        assert complaint.sla_due_at is not None
        expected = complaint.created_at + timedelta(hours=24)
        diff = abs((complaint.sla_due_at - expected).total_seconds())
        assert diff < 5

    def test_applies_priority_specific_rule(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.crit@test.com',
                                               priority='CRITICAL')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        assert rule.name == 'CRITICAL default'
        assert rule.priority is SmartPriority.CRITICAL
        assert float(rule.resolve_within_hours) == 4.0

    def test_apply_sla_never_overwrites(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.stamp@test.com')
        stamped = complaint.sla_due_at
        result = apply_sla_to_complaint(seeded_db, complaint)
        assert result is None  # already stamped
        assert complaint.sla_due_at == stamped

    def test_applies_when_category_priority_match_exists(self, seeded_db):
        cat = cat_id(seeded_db, 'IT_PORTAL')
        make_rule(seeded_db, name='IT MEDIUM custom', priority=SmartPriority.MEDIUM,
                  hours='3', category_id=cat)
        complaint = Complaint(
            ticket_number=f'SC-TEST-{uuid.uuid4().hex[:8].upper()}',
            title='Custom rule test',
            description='Should pick custom category+priority rule',
            reported_by=make_fast_user(seeded_db, email='sla.customr@test.com', role_code='STUDENT').id,
            department_id=dept_id(seeded_db),
            category_id=cat,
            priority=SmartPriority.MEDIUM,
            status=SmartStatus.SUBMITTED,
        )
        seeded_db.add(complaint)
        seeded_db.flush()
        applied = apply_sla_to_complaint(seeded_db, complaint)
        assert applied is not None
        assert applied.name == 'IT MEDIUM custom'
        assert complaint.sla_due_at == complaint.created_at + timedelta(hours=3)

    def test_no_sla_when_no_applicable_rule(self, seeded_db):
        for r in seeded_db.scalars(select(SlaRule)).all():
            r.is_active = False
        seeded_db.flush()
        complaint = Complaint(
            ticket_number=f'SC-TEST-{uuid.uuid4().hex[:8].upper()}',
            title='No rule test',
            description='No active rule should be selected',
            reported_by=make_fast_user(seeded_db, email='sla.norule@test.com', role_code='STUDENT').id,
            department_id=dept_id(seeded_db),
            priority=SmartPriority.LOW,
            status=SmartStatus.SUBMITTED,
        )
        seeded_db.add(complaint)
        seeded_db.flush()
        applied = apply_sla_to_complaint(seeded_db, complaint)
        assert applied is None
        assert complaint.sla_rule_id is None
        assert complaint.sla_due_at is None


# ---------------- SLA evaluation ----------------


class TestSlaEvaluation:
    def test_on_track_before_warning(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.ontrack@test.com')
        now = complaint.created_at + timedelta(hours=1)
        ev = evaluate_complaint(seeded_db, complaint, now=now)
        assert ev.state == SlaState.ON_TRACK

    def test_warning_at_threshold(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.warn@test.com')
        warning_at = complaint.created_at + timedelta(hours=19.2)
        ev = evaluate_complaint(seeded_db, complaint, now=warning_at)
        assert ev.state == SlaState.WARNING

    def test_breached_after_deadline(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.breach@test.com')
        due_at = complaint.sla_due_at
        assert due_at is not None
        ev = evaluate_complaint(seeded_db, complaint, now=due_at + timedelta(seconds=1))
        assert ev.state == SlaState.BREACHED

    def test_resolved_on_time(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.resok@test.com')
        due_at = complaint.sla_due_at
        complaint.status = SmartStatus.RESOLVED
        complaint.resolved_at = due_at - timedelta(hours=1)
        seeded_db.flush()
        ev = evaluate_complaint(seeded_db, complaint, now=due_at)
        assert ev.state == SlaState.RESOLVED_OK

    def test_resolved_late(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.reslate@test.com')
        due_at = complaint.sla_due_at
        complaint.status = SmartStatus.RESOLVED
        complaint.resolved_at = due_at + timedelta(hours=2)
        seeded_db.flush()
        ev = evaluate_complaint(seeded_db, complaint, now=due_at + timedelta(hours=3))
        assert ev.state == SlaState.RESOLVED_LATE

    def test_no_sla_when_no_rule(self, client, seeded_db):
        for r in seeded_db.scalars(select(SlaRule)).all():
            r.is_active = False
        seeded_db.flush()
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.nosla@test.com')
        ev = evaluate_complaint(seeded_db, complaint, now=datetime.now(UTC))
        assert ev.state == SlaState.NO_SLA


# ---------------- escalation (service) ----------------


class TestEscalationService:
    def test_is_escalation_due_no_window_uses_deadline(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.edue1@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        assert rule.escalate_after_hours is None
        assert is_escalation_due(complaint, rule, now=complaint.created_at + timedelta(hours=23)) is False
        assert is_escalation_due(complaint, rule, now=complaint.sla_due_at) is True

    def test_is_escalation_due_with_short_window(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.edue2@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        seeded_db.flush()
        assert is_escalation_due(complaint, rule, now=complaint.created_at + timedelta(seconds=1)) is False
        assert is_escalation_due(complaint, rule, now=complaint.created_at + timedelta(minutes=1)) is True

    def test_escalate_fires_and_records_history_assignment_audit(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escfire@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.esc.actor@test.com', role_code='DEPARTMENT_HEAD',
                               department_code='IT_PORTAL')
        # Create a STAFF member for the escalation to assign to
        staff = make_fast_user(seeded_db, email='sla.esc.staff@test.com', role_code='STAFF',
                               department_code='IT_PORTAL')
        result = escalate_complaint(seeded_db, complaint, actor=actor,
                                    now=complaint.created_at + timedelta(minutes=5))
        assert result.escalated is True
        assert result.target_role_code == 'STAFF'

        seeded_db.refresh(complaint)
        assert complaint.status == SmartStatus.ESCALATED
        assert complaint.escalated_count == 1

        history = seeded_db.scalars(
            select(ComplaintStatusHistory).where(
                ComplaintStatusHistory.complaint_id == complaint.id
            )
        ).all()
        assert len(history) >= 2
        assert any(h.to_status == SmartStatus.ESCALATED for h in history)

        ah = seeded_db.scalar(
            select(AssignmentHistory).where(
                AssignmentHistory.complaint_id == complaint.id,
                AssignmentHistory.assignment_type == 'ESCALATION',
            )
        )
        assert ah is not None
        assert ah.status == 'PENDING'

        audit = seeded_db.scalar(
            select(AuditLog).where(
                AuditLog.action == 'COMPLAINT.ESCALATE',
                AuditLog.entity_id == str(complaint.id),
            )
        )
        assert audit is not None
        assert audit.new_values['status'] == 'ESCALATED'
        assert audit.new_values['target_role'] == 'STAFF'

    def test_escalation_prevents_repeated_escalation(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escrepeat@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.escact2@test.com', role_code='DEPARTMENT_HEAD',
                               department_code='IT_PORTAL')
        r1 = escalate_complaint(seeded_db, complaint, actor=actor,
                                now=complaint.created_at + timedelta(minutes=5))
        assert r1.escalated is True

        r2 = escalate_complaint(seeded_db, complaint, actor=actor,
                                now=complaint.created_at + timedelta(minutes=10))
        assert r2.escalated is False
        assert 'already' in r2.reason.lower() or 'cannot' in r2.reason.lower()

        seeded_db.refresh(complaint)
        assert complaint.escalated_count == 1
        assert complaint.status == SmartStatus.ESCALATED

    def test_escalation_requires_due_window(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escsoon@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.escact3@test.com', role_code='DEPARTMENT_HEAD',
                               department_code='IT_PORTAL')
        result = escalate_complaint(seeded_db, complaint, actor=actor,
                                    now=complaint.created_at + timedelta(seconds=1))
        assert result.escalated is False
        assert 'window' in result.reason.lower() or 'not' in result.reason.lower()

    def test_escalation_blocked_for_terminal_status(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escterm@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        complaint.status = SmartStatus.RESOLVED
        complaint.resolved_at = datetime.now(UTC)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.escact4@test.com', role_code='DEPARTMENT_HEAD',
                               department_code='IT_PORTAL')
        result = escalate_complaint(seeded_db, complaint, actor=actor,
                                    now=complaint.created_at + timedelta(minutes=5))
        assert result.escalated is False
        assert 'cannot' in result.reason.lower()

    def test_no_repeat_after_rejected(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escrej@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        complaint.status = SmartStatus.REJECTED
        complaint.resolved_at = datetime.now(UTC)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.escact5@test.com', role_code='DEPARTMENT_HEAD',
                               department_code='IT_PORTAL')
        result = escalate_complaint(seeded_db, complaint, actor=actor,
                                    now=complaint.created_at + timedelta(minutes=5))
        assert result.escalated is False

    def test_run_escalation_pass_skips_not_due(self, seeded_db):
        cat = cat_id(seeded_db, 'IT_PORTAL')
        make_rule(seeded_db, name='long window', priority=SmartPriority.MEDIUM,
                  hours='100', category_id=cat,
                  escalate_after_hours=Decimal('99'),
                  escalation_target_role_id=staff_role_id(seeded_db))
        reporter = make_fast_user(seeded_db, email='sla.passskip@test.com', role_code='STUDENT')
        complaint = Complaint(
            ticket_number=f'SC-TEST-{uuid.uuid4().hex[:8].upper()}',
            title='Pass skip test',
            description='Should not be escalated (window not reached)',
            reported_by=reporter.id,
            department_id=dept_id(seeded_db),
            category_id=cat,
            priority=SmartPriority.MEDIUM,
            status=SmartStatus.SUBMITTED,
        )
        seeded_db.add(complaint)
        seeded_db.flush()
        # Stamp the complaint with its matched rule (category+priority) so the
        # sweep actually considers it; the 99 h escalation window keeps it
        # not-due at sweep time.
        apply_sla_to_complaint(seeded_db, complaint)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.passskip.actor@test.com', role_code='ADMIN')
        results = run_escalation_pass(seeded_db, actor=actor, request=None)
        by_id = {r.complaint_id: r for r in results}
        assert by_id[complaint.id].escalated is False
        assert 'window' in by_id[complaint.id].reason.lower() or 'not' in by_id[complaint.id].reason.lower()


# ---------------- escalation API ----------------


class TestEscalationApi:
    def test_escalate_endpoint_rbac(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escapi1@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        actor = make_fast_user(seeded_db, email='sla.escapi.actor@example.com', role_code='DEPARTMENT_HEAD',
                               department_code='IT_PORTAL')
        token = user_token(seeded_db, actor)
        # The endpoint evaluates the escalation window against real wall-clock
        # time, so backdate the complaint to before the 0.01 h (36 s) window.
        complaint.created_at = datetime.now(UTC) - timedelta(minutes=5)
        seeded_db.flush()

        response = client.post(
            f'/api/v1/complaints/{complaint.id}/escalate',
            headers=auth_header(token),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['escalated'] is True
        assert body['target_role_code'] == 'STAFF'

    def test_escalate_endpoint_student_cannot_escalate(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escapi2@test.com')
        rule = seeded_db.get(SlaRule, complaint.sla_rule_id)
        assert rule is not None
        rule.escalate_after_hours = Decimal('0.01')
        rule.escalation_target_role_id = staff_role_id(seeded_db)
        seeded_db.flush()

        student = make_fast_user(seeded_db, email='sla.escapi.student@example.com', role_code='STUDENT')
        student_token = user_token(seeded_db, student)

        response = client.post(
            f'/api/v1/complaints/{complaint.id}/escalate',
            headers=auth_header(student_token),
        )
        assert response.status_code in (401, 403, 404), response.text

    def test_escalate_endpoint_unauthenticated(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.escapi3@test.com')
        response = client.post(f'/api/v1/complaints/{complaint.id}/escalate')
        assert response.status_code == 401, response.text


# ---------------- SLA read endpoint ----------------


class TestSlaReadEndpoint:
    def test_get_sla_returns_state_and_deadline(self, client, seeded_db):
        complaint, token = make_student_complaint(client, seeded_db, 'sla.getsla@test.com')
        response = client.get(f'/api/v1/complaints/{complaint.id}/sla',
                              headers=auth_header(token))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['state'] == 'ON_TRACK'
        assert body['sla_due_at'] is not None
        assert body['warning_at'] is not None
        assert body['escalate_at'] is None
        assert body['rule_name'] == 'MEDIUM default'
        assert body['escalated_count'] == 0
        assert body['evaluated_at'] is not None

    def test_get_sla_no_sla_for_unstamped(self, client, seeded_db):
        for r in seeded_db.scalars(select(SlaRule)).all():
            r.is_active = False
        seeded_db.flush()
        complaint, token = make_student_complaint(client, seeded_db, 'sla.getslanosla@test.com')
        response = client.get(f'/api/v1/complaints/{complaint.id}/sla',
                              headers=auth_header(token))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['state'] == 'NO_SLA'
        assert body['sla_due_at'] is None
        assert body['rule_name'] is None

    def test_get_sla_breach_state(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.getslablach@test.com')
        due_at = complaint.sla_due_at
        assert due_at is not None
        past = due_at + timedelta(seconds=5)
        ev = evaluate_complaint(seeded_db, complaint, now=past)
        assert ev.state == SlaState.BREACHED

    def test_get_sla_requires_authentication(self, client, seeded_db):
        complaint, _ = make_student_complaint(client, seeded_db, 'sla.getslauna@test.com')
        response = client.get(f'/api/v1/complaints/{complaint.id}/sla')
        assert response.status_code == 401, response.text
# ---------------- SLA rule list RBAC ----------------


class TestSlaRuleReadRbac:
    """SLA rule rows are operational configuration.

    Students never consume them (the complaint SLA panel uses
    ``GET /complaints/{id}/sla``), so the rule list and the single-rule read
    are restricted to STAFF / DEPARTMENT_HEAD / PBL_COORDINATOR / ADMIN.
    """

    def test_rule_list_requires_authentication(self, client, seeded_db):
        assert client.get(SLA_RULES).status_code == 401

    def test_rule_list_is_forbidden_for_student(self, client, seeded_db):
        student = make_fast_user(seeded_db, email='sla.rules.student@example.com')
        response = client.get(SLA_RULES, headers=auth_header(user_token(seeded_db, student)))
        assert response.status_code == 403, response.text

    def test_rule_list_allows_operational_roles(self, client, seeded_db):
        for email, role_code, department_code in (
            ('sla.rules.staff@example.com', 'STAFF', 'IT_PORTAL'),
            ('sla.rules.head@example.com', 'DEPARTMENT_HEAD', 'IT_PORTAL'),
            ('sla.rules.pbl@example.com', 'PBL_COORDINATOR', None),
            ('sla.rules.admin@example.com', 'ADMIN', None),
        ):
            user = make_fast_user(seeded_db, email=email, role_code=role_code,
                                  department_code=department_code)
            response = client.get(SLA_RULES, headers=auth_header(user_token(seeded_db, user)))
            assert response.status_code == 200, f'{role_code}: {response.text}'

    def test_single_rule_read_is_forbidden_for_student(self, client, seeded_db):
        rule = seeded_db.scalars(select(SlaRule)).first()
        assert rule is not None
        student = make_fast_user(seeded_db, email='sla.rules.one.student@example.com')
        response = client.get(f'{SLA_RULES}/{rule.id}',
                              headers=auth_header(user_token(seeded_db, student)))
        assert response.status_code == 403, response.text

    def test_student_can_still_read_their_complaint_sla(self, client, seeded_db):
        """Least privilege must not remove the student-facing SLA panel."""
        complaint, token = make_student_complaint(client, seeded_db, 'sla.rules.slaok@test.com')
        response = client.get(f'{COMP_BASE}/{complaint.id}/sla', headers=auth_header(token))
        assert response.status_code == 200, response.text
