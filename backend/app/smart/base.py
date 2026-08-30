"""Classifier interface (Phase 7).

The rest of the application depends only on this tiny ABC and the
:class:`ClassificationResult` value object. The concrete rule-based
implementation lives in :mod:`app.smart.rule_based_classifier`; a future
ML/LLM classifier can replace it behind the exact same interface.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field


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


class Classifier(abc.ABC):
    """Minimal abstraction for a complaint-text classifier."""

    @abc.abstractmethod
    def classify(self, title: str, description: str) -> ClassificationResult:
        """Classify a complaint from its title and description text."""