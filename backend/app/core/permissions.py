"""RBAC foundations (Phase 3).

Role codes mirror the seeded ``roles`` table (``app/db/seed.py``) and
DATABASE_SCHEMA.md. Phase 3 ships the *authorisation vocabulary* plus reusable
FastAPI dependency factories (:mod:`app.api.v1.dependencies`) — complaint-level
permissions arrive with the workflow phases, per DEVELOPMENT_PLAN.md.
"""

from __future__ import annotations

# Canonical role codes (natural keys of roles.code).
STUDENT = "STUDENT"
FACULTY = "FACULTY"
STAFF = "STAFF"
DEPARTMENT_HEAD = "DEPARTMENT_HEAD"
PBL_COORDINATOR = "PBL_COORDINATOR"
ADMIN = "ADMIN"

ALL_ROLES: frozenset[str] = frozenset(
    {STUDENT, FACULTY, STAFF, DEPARTMENT_HEAD, PBL_COORDINATOR, ADMIN}
)

# Roles a public /auth/register request may request (anything else — STAFF,
# DEPARTMENT_HEAD, PBL_COORDINATOR, ADMIN — must be granted by an ADMIN via the
# controlled user-management endpoints of Phase 4). Never widen this set.
SELF_REGISTRATION_ROLES: frozenset[str] = frozenset({STUDENT, FACULTY})

DEFAULT_REGISTRATION_ROLE = STUDENT

AUTHENTICATED_USER = "authenticated"
"""Pseudo-role constant used to mark entries accessible to any active user."""

# Permission-group foundations (per Phase 3 brief §8 — extended, not replaced,
# by later phases):
RESOLVER_ROLES = frozenset({STAFF})                 # works complaint queues
DEPARTMENT_SCOPED_ROLES = frozenset({DEPARTMENT_HEAD})  # department-level actions
PBL_PROGRAMME_ROLES = frozenset({PBL_COORDINATOR})  # PBL-specific actions
SYSTEM_ADMINISTRATORS = frozenset({ADMIN})          # full administration

PRIVILEGED_ROLES: frozenset[str] = (
    RESOLVER_ROLES | DEPARTMENT_SCOPED_ROLES | PBL_PROGRAMME_ROLES | SYSTEM_ADMINISTRATORS
)

# Phase 4 management matrix — what each group may do. These are the *project's*
# permission groups surfaced as data (in addition to the direct role codes), so
# the frontend and later phases can render role-appropriate actions without
# duplicating the RBAC logic.
MANAGE_DEPARTMENTS: frozenset[str] = frozenset({ADMIN})
MANAGE_CATEGORIES: frozenset[str] = frozenset({ADMIN})
LIST_ALL_USERS: frozenset[str] = frozenset({ADMIN})
LIST_DEPARTMENT_USERS: frozenset[str] = frozenset({ADMIN, DEPARTMENT_HEAD})
SELF_SERVICE_ROLES: frozenset[str] = frozenset({STUDENT, FACULTY, STAFF,
                                                DEPARTMENT_HEAD,
                                                PBL_COORDINATOR, ADMIN})


def is_known_role(code: str) -> bool:
    return code in ALL_ROLES
