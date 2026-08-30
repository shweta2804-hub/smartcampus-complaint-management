"""Smart Engine preview endpoint (Phase 7).

``POST /smart/classify`` exposes the classifier to any authenticated user so
the results are inspectable from the Swagger UI / a dev client before it is
wired into more of the flow. The real integration point is ``POST /complaints``
(where an explicit user category always wins).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.v1.dependencies import require_authenticated_user
from app.models.identity import User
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
    """Output of the preview — mirrors :class:`ClassificationResult`."""

    category_code: str | None
    confidence: float
    matched_keywords: list[str]
    issue: str | None
    location: str | None
    # Category display name from the loaded rule data (handy for the UI).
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