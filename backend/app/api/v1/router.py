"""Aggregates all v1 routers into one APIRouter mounted by the app factory."""

from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    attachments,
    audit,
    auth,
    categories,
    complaints,
    dashboard,
    departments,
    health,
    notifications,
    smart,
    staff,
    users,
)

from app.api.v1 import slas
api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(users.roles_router)
api_router.include_router(departments.router)
api_router.include_router(categories.router)
api_router.include_router(complaints.router)
api_router.include_router(attachments.router)
api_router.include_router(staff.router)
api_router.include_router(notifications.router)
api_router.include_router(slas.sla_rules_router)
api_router.include_router(slas.complaint_sla_router)
api_router.include_router(smart.router)
api_router.include_router(health.router)
api_router.include_router(dashboard.router)
api_router.include_router(analytics.router)
api_router.include_router(audit.router)

