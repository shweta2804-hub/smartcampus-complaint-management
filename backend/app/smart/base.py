"""Smart Engine interfaces (Phases 7–8).

The application depends only on these small ABCs and the dataclasses that
travel with them. The concrete rule-based implementations live in
:mod:`app.smart.rule_based_classifier` and
:mod:`app.smart.priority_engine`; a future ML/LLM classifier can replace
either behind the exact same interfaces.
"""

from __future__ import annotations

import abc
import uuid
from dataclasses import dataclass, field

from app.models.enums import SmartPriority
from app.models.enums import SmartSeverity


@dataclass(frozen=True)
class ClassificationResult:
    """Output of :meth:`Classifier.classify`.

    ``category_code`` is the DB natural key of the *seeded* complaint category
    (see ``app/db/seed.py`` ``CATEGORIES``) — the classifier never invents a
    category concept that does not exist in the database.

    ``confidence`` is a human-friendly 0–1 value. When no keyword matches at
    all, ``category_code`` is ``None`` and ``confidence`` is ``0.0``.
    """

    category_code: str | None
    confidence: float
    matched_keywords: list[str] = field(default_factory=list)
    issue: str | None = None
    location: str | None = None


@dataclass(frozen=True)
class PriorityResult:
    """Output of :meth:`PriorityEngine.compute_priority`.

    Every numeric field is a simple float so the whole breakdown can be
    serialised to the ``priority_elements`` JSONB column and shown on a
    dashboard.  ``explanation`` is a short human-readable sentence suitable
    for display.
    """

    priority: SmartPriority
    score: float
    severity_score: float
    urgency_score: float
    category_risk_score: float
    scale_score: float
    urgency_matched: list[str] = field(default_factory=list)
    explanation: str = ""


class Classifier(abc.ABC):
    """Minimal abstraction for a complaint-text classifier."""

    @abc.abstractmethod
    def classify(self, title: str, description: str) -> ClassificationResult:
        """Classify a complaint from its title and description text."""


@dataclass(frozen=True)
class RoutingResult:
    """Output of :meth:`RoutingEngine.route` (Phase 9).

    ``department_code`` is always the natural key of a *seeded* department —
    the engine never invents one. ``rule`` names the routing rule that won
    (``CATEGORY_DEFAULT`` / ``NO_CATEGORY_FALLBACK``) so decisions are
    auditable and easy to explain.
    """

    department_code: str
    rule: str
    reason: str = ""


@dataclass(frozen=True)
class AssignmentResult:
    """Output of :meth:`AssignmentEngine.select` (Phase 9).

    ``assignee_id`` is ``None`` when no staff member is eligible; the service
    layer turns that into a clear 409 for the API client.
    """

    assignee_id: uuid.UUID | None
    full_name: str | None
    open_count: int | None
    rule: str
    reason: str = ""


@dataclass(frozen=True)
class DuplicateMatch:
    """Output of :meth:`DuplicateDetector.detect` (Phase 10).

    ``is_duplicate`` is ``True`` only when the best similarity score meets the
    configured threshold. ``matched_complaint_id`` is the "master" complaint
    the new one is a duplicate of (``None`` when it is not a duplicate); the
    new complaint then becomes a *member* of that master incident.
    """

    is_duplicate: bool
    similarity_score: float
    matched_complaint_id: uuid.UUID | None = None
    reason: str = ""