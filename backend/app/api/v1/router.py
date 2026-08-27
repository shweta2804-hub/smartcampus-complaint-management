"""Aggregates all v1 routers into one APIRouter mounted by the app factory."""

from fastapi import APIRouter

from app.api.v1 import auth, health

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(health.router)