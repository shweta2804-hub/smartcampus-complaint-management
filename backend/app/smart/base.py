"""Smart Engine interfaces (Phases 7–8).

The application depends only on these small ABCs and the dataclasses that
travel with them. The concrete rule-based implementations live in
:mod:`app.smart.rule_based_classifier` and
:mod:`app.smart.priority_engine`; a future ML/LLM classifier can replace
either behind the exact same interfaces.
"""

from __future__ import annotations

import abc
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