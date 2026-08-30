"""Smart Engine preview endpoints (Phases 7-8).

POST /smart/classify exposes the Phase 7 classifier and
POST /smart/priority exposes the Phase 8 priority engine. Both are
available to any authenticated user so results are inspectable from the
Swagger UI / a dev client. The real integration point is POST /complaints
(where an explicit user category / priority always wins).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.v1.dependencies import require_authenticated_user
from app.models.enums import SmartSeverity
from app.models.identity import User
from app.smart.priority_engine import PriorityEngine
from app.smart.rule_based_classifier import (
    RuleBasedClassifier,
    category_display_name,
)

router = APIRouter(prefix="/smart", tags=["smart"])


class ClassifyRequest(BaseModel):
    """Input contract for the classification preview."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10_000)

    @field_validator("title", "description", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class ClassifyResponse(BaseModel):
    """Output of the preview - mirrors ClassificationResult."""

    category_code: str | None
    confidence: float
    matched_keywords: list[str]
    issue: str | None
    location: str | None
    category_name: str | None


@router.post("/classify", response_model=ClassifyResponse)
def classify_preview(
    payload: ClassifyRequest,
    current: User = Depends(require_authenticated_user),
) -> ClassifyResponse:
    """Preview classification for a piece of complaint text (any logged-in user)."""
    result = RuleBasedClassifier().classify(payload.title, payload.description)
    return ClassifyResponse(
        category_code=result.category_code,
        confidence=result.confidence,
        matched_keywords=result.matched_keywords,
        issue=result.issue,
        location=result.location,
        category_name=category_display_name(result.category_code),
    )


class PriorityRequest(BaseModel):
    """Input contract for the priority preview."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10_000)
    severity: SmartSeverity = SmartSeverity.MEDIUM
    affected_users_count: int = Field(default=1, ge=1, le=1_000_000)
    category_code: str | None = None

    @field_validator("title", "description", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class PriorityResponse(BaseModel):
    """Output of the priority preview - mirrors PriorityResult."""

    priority: str
    score: float
    severity_score: float
    urgency_score: float
    category_risk_score: float
    scale_score: float
    urgency_matched: list[str]
    explanation: str


@router.post("/priority", response_model=PriorityResponse)
def priority_preview(
    payload: PriorityRequest,
    current: User = Depends(require_authenticated_user),
) -> PriorityResponse:
    """Preview priority scoring for a complaint (any logged-in user)."""
    result = PriorityEngine().compute_priority(
        payload.title,
        payload.description,
        payload.severity,
        payload.affected_users_count,
        payload.category_code,
    )
    return PriorityResponse(
        priority=result.priority.value,
        score=result.score,
        severity_score=result.severity_score,
        urgency_score=result.urgency_score,
        category_risk_score=result.category_risk_score,
        scale_score=result.scale_score,
        urgency_matched=result.urgency_matched,
        explanation=result.explanation,
    )
