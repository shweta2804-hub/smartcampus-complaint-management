"""Idempotent reference-data seeding (DATABASE_SCHEMA.md → "Migrations & Seed").

Phase 2 scope: static reference data only — roles, departments, categories and
the default SLA matrix. Users (with hashed passwords) are seeded in Phase 3
once password hashing exists.

Usage:
    python -m app.db.seed

Safe to run repeatedly; every upsert keys on a natural unique code/email.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import ComplaintCategory, Department, Role, SlaRule, User
from app.models.enums import SmartPriority

logger = logging.getLogger("smartcampus.seed")

# Roles (codes are stable natural keys).
ROLES: list[tuple[str, str, str | None]] = [
    ("STUDENT", "Student", "Student portal user"),
    ("FACULTY", "Faculty", "Faculty member"),
    ("STAFF", "Staff", "Department staff who resolves complaints"),
    ("DEPARTMENT_HEAD", "Department Head", "Head of a service department"),
    ("PBL_COORDINATOR", "PBL Coordinator", "Coordinates PBL / project work"),
    ("ADMIN", "Admin", "System administrator"),
]

# Departments (name, code, description).
DEPARTMENTS: list[tuple[str, str, str | None]] = [
    ("Classroom Maintenance", "CLASSROOM_MAINTENANCE", None),
    ("PBL Management", "PBL_MANAGEMENT", None),
    ("Laboratory Services", "LABORATORY", None),
    ("Library", "LIBRARY", None),
    ("Examination Cell", "EXAMINATION", None),
    ("Attendance Cell", "ATTENDANCE", None),
    ("Hostel Administration", "HOSTEL", None),
    ("Infrastructure", "INFRASTRUCTURE", None),
    ("Transport", "TRANSPORT", None),
    ("IT & Portal", "IT_PORTAL", None),
    ("Canteen", "CANTEEN", None),
    ("Sports & Events", "SPORTS_EVENTS", None),
    ("General", "OTHER", None),
]

# Complaint categories (code, name, default department code, description).
CATEGORIES: list[tuple[str, str, str, str | None]] = [
    ("CLASSROOM_MALFUNCTION", "Classroom Malfunction", "CLASSROOM_MAINTENANCE", None),
    ("PBL_MANAGEMENT", "PBL Management", "PBL_MANAGEMENT", None),
    ("LABORATORY", "Laboratory", "LABORATORY", None),
    ("LIBRARY", "Library", "LIBRARY", None),
    ("EXAMINATION", "Examination", "EXAMINATION", None),
    ("ATTENDANCE", "Attendance", "ATTENDANCE", None),
    ("HOSTEL", "Hostel", "HOSTEL", None),
    ("INFRASTRUCTURE", "Infrastructure", "INFRASTRUCTURE", None),
    ("TRANSPORT", "Transport", "TRANSPORT", None),
    ("IT_PORTAL", "IT & Portal", "IT_PORTAL", None),
    ("CANTEEN", "Canteen", "CANTEEN", None),
    ("SPORTS_EVENTS", "Sports & Events", "SPORTS_EVENTS", None),
    ("OTHER", "Other", "OTHER", None),
]

# SLA matrix (name, priority, resolve hours, warning pct). Category = NULL so
# these are the priority-only fallback rules (lookup: category → priority).
SLA_RULES: list[tuple[str, SmartPriority, int, Decimal]] = [
    ("CRITICAL default", SmartPriority.CRITICAL, 4, Decimal("0.80")),
    ("HIGH default", SmartPriority.HIGH, 12, Decimal("0.80")),
    ("MEDIUM default", SmartPriority.MEDIUM, 24, Decimal("0.80")),
    ("LOW default", SmartPriority.LOW, 72, Decimal("0.80")),
]


def _upsert_role(session: Session, code: str, name: str, description: str | None) -> Role:
    role = session.scalar(select(Role).where(Role.code == code))
    if role is None:
        role = Role(code=code, name=name, description=description)
        session.add(role)
    else:
        role.name = name
        role.description = description
    return role


def _upsert_department(
    session: Session, name: str, code: str, description: str | None
) -> Department:
    dept = session.scalar(select(Department).where(Department.code == code))
    if dept is None:
        dept = Department(name=name, code=code, description=description)
        session.add(dept)
    else:
        dept.name = name
        dept.description = description
    return dept


def _upsert_category(
    session: Session,
    code: str,
    name: str,
    department: Department,
    description: str | None,
) -> ComplaintCategory:
    category = session.scalar(select(ComplaintCategory).where(ComplaintCategory.code == code))
    if category is None:
        category = ComplaintCategory(
            code=code, name=name, default_department=department, description=description
        )
        session.add(category)
    else:
        category.name = name
        category.default_department = department
        category.description = description
    return category


def _upsert_sla(
    session: Session, name: str, priority: SmartPriority, hours: int, warning_pct: Decimal
) -> SlaRule:
    rule = session.scalar(
        select(SlaRule).where(SlaRule.category_id.is_(None), SlaRule.priority == priority)
    )
    if rule is None:
        rule = SlaRule(
            name=name,
            priority=priority,
            resolve_within_hours=hours,
            warning_at_pct=warning_pct,
        )
        session.add(rule)
    else:
        rule.name = name
        rule.resolve_within_hours = hours
        rule.warning_at_pct = warning_pct
        rule.is_active = True
    return rule


def seed_demo_users(session: Session) -> dict[str, int]:
    """Optionally seed one demo user per role (DATABASE_SCHEMA.md "Phase 3+").

    **Opt-in and dev-only**: enabled by ``SEED_DEMO_USERS=true``; refused when
    ``APP_ENV=production`` unless ``SEED_DEMO_PASSWORD`` was explicitly provided.
    Passwords come from ``SEED_DEMO_PASSWORD`` (default below is a documented,
    non-secret development value). Existing users are never overwritten — in
    particular their password hashes stay untouched.
    """
    import os

    from app.core.config import settings as app_settings
    from app.core.security import hash_password

    enabled = os.environ.get("SEED_DEMO_USERS", "").strip().lower() in {"1", "true", "yes"}
    if not enabled:
        return {"users": 0}

    demo_password = os.environ.get("SEED_DEMO_PASSWORD", "Demo#12345")
    if app_settings.app_env == "production" and "SEED_DEMO_PASSWORD" not in os.environ:
        logger.error("Refusing to seed demo users in production without SEED_DEMO_PASSWORD.")
        return {"users": 0}

    password_hash = hash_password(demo_password)
    departments = {d.code: d for d in session.scalars(select(Department)).all()}
    roles = {r.code: r for r in session.scalars(select(Role)).all()}

    # (email, full_name, role_code, department_code, roll_no)
    DEMO_USERS: list[tuple[str, str, str, str | None, str | None]] = [
        ("admin@smartcampus.edu", "System Administrator", "ADMIN", None, None),
        (
            "deptheads@smartcampus.edu",
            "Head of IT & Portal",
            "DEPARTMENT_HEAD",
            "IT_PORTAL",
            None,
        ),
        ("staff@smartcampus.edu", "Portal Support Staff", "STAFF", "IT_PORTAL", None),
        ("pbl@smartcampus.edu", "PBL Coordinator", "PBL_COORDINATOR", None, None),
        ("faculty@smartcampus.edu", "Prof. Demo Faculty", "FACULTY", None, None),
        ("student@smartcampus.edu", "Demo Student", "STUDENT", None, "RA2211003010001"),
    ]

    created = 0
    for email, full_name, role_code, dept_code, roll_no in DEMO_USERS:
        if session.scalar(select(User.id).where(User.email == email)) is not None:
            continue  # never touch an existing account (incl. its password hash)
        session.add(
            User(
                email=email,
                full_name=full_name,
                roll_no=roll_no,
                password_hash=password_hash,
                role_id=roles[role_code].id,
                department_id=departments[dept_code].id if dept_code else None,
            )
        )
        created += 1

    logger.info("demo users seeded: %s created (roles: %s)", created, sorted(roles))
    return {"users": created}


def run_seed(session: Session) -> dict[str, dict[str, int]]:
    """Idempotently seed reference data. Returns per-table created/updated counts."""
    created = {"roles": 0, "departments": 0, "categories": 0, "sla_rules": 0}
    updated = {"roles": 0, "departments": 0, "categories": 0, "sla_rules": 0}

    for code, name, description in ROLES:
        exists = session.scalar(select(Role.id).where(Role.code == code)) is not None
        _upsert_role(session, code, name, description)
        (updated if exists else created)["roles"] += 1

    departments: dict[str, Department] = {}
    for name, code, description in DEPARTMENTS:
        exists = session.scalar(select(Department.id).where(Department.code == code)) is not None
        departments[code] = _upsert_department(session, name, code, description)
        (updated if exists else created)["departments"] += 1

    for code, name, dept_code, description in CATEGORIES:
        exists = (
            session.scalar(select(ComplaintCategory.id).where(ComplaintCategory.code == code))
            is not None
        )
        _upsert_category(session, code, name, departments[dept_code], description)
        (updated if exists else created)["categories"] += 1

    for name, priority, hours, warning_pct in SLA_RULES:
        exists = session.scalar(
            select(SlaRule.id).where(
                SlaRule.category_id.is_(None), SlaRule.priority == priority
            )
        ) is not None
        _upsert_sla(session, name, priority, hours, warning_pct)
        (updated if exists else created)["sla_rules"] += 1

    stats = {"created": created, "updated": updated}
    logger.info("seed complete: %s", stats)
    return stats


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    with SessionLocal() as session:
        stats = run_seed(session)
        demo_stats = seed_demo_users(session)  # opt-in via SEED_DEMO_USERS=true
        session.commit()
        logger.info("committed: %s + %s", stats, demo_stats)


if __name__ == "__main__":
    main()