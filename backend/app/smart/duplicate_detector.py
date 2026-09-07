"""Duplicate complaint detection (Phase 10).

Explainable token-based algorithm, in order:

1. **Tokenize** — normalize title + description (lowercase, strip punctuation,
   collapse whitespace, split into words) using the Phase 7 text utilities.
2. **De-noise** — drop very common stopwords (``the``, ``is``, ``not``, …) so
   they cannot inflate similarity between unrelated complaints.
3. **Candidate scope** — only *non-terminal* complaints (SUBMITTED … ESCALATED)
   are compared (RESOLVED / REJECTED / CLOSED no longer matter), never the
   complaint against itself, and same-category complaints are preferred when a
   category is known.
4. **Jaccard similarity** for each candidate::

       |A ∩ B|         (words both complaints use)
       -------  =      ---------------------------
       |A ∪ B|         (all distinct words either complaint uses)

5. **Decide** — if the best similarity score meets the configured threshold,
   the new complaint is flagged a duplicate and the best matching complaint
   becomes its *master incident*; ``duplicate_groups`` records the membership
   (``matched_by='JACCARD'``).

Threshold comes from ``DUPLICATE_SIMILARITY_THRESHOLD`` (default 0.55). The
engine is conservative and never blocks creation — it only informs.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.complaint import Complaint
from app.services.assignment_service import ACTIVE_STATUSES
from app.smart.base import DuplicateMatch
from app.utils.text import tokenize

# Words too common to carry any discriminating signal between complaints.
STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
        "is", "are", "was", "were", "be", "been", "it", "this", "that",
        "these", "those", "my", "our", "i", "you", "we", "not", "no", "please",
        "have", "has", "had", "do", "does", "did", "can", "will", "would",
        "there", "here", "from", "at", "by", "as", "very", "so", "if", "and",
    }
)

# Constant written into duplicate_groups.matched_by for rule-based detection.
MATCHED_BY = "JACCARD"


def jaccard(tokens_a: set[str], tokens_b: set[str]) -> float:
    """Jaccard similarity between two token sets (0.0–1.0)."""
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


class DuplicateDetector:
    """Deterministic token-Jaccard duplicate detector.

    Pure decision logic lives in :meth:`detect`, which queries the database
    for candidate complaints and returns a :class:`DuplicateMatch`. It never
    writes anything — callers (the routing/API layer) decide what to persist.
    """

    def __init__(self, threshold: float | None = None):
        self.threshold = (
            threshold
            if threshold is not None
            else settings.duplicate_similarity_threshold
        )

    def detect(
        self,
        db: Session,
        *,
        title: str,
        description: str,
        category_id: uuid.UUID | None = None,
        exclude_complaint_id: uuid.UUID | None = None,
    ) -> DuplicateMatch:
        """Find the most similar non-terminal complaint (same category first)."""
        new_tokens = self._meaningful_tokens(f"{title} {description}")
        if not new_tokens:
            return DuplicateMatch(
                is_duplicate=False,
                similarity_score=0.0,
                reason="Nothing meaningful to compare (empty or stopword-only text).",
            )

        candidates = self._candidates(
            db, category_id=category_id, exclude_complaint_id=exclude_complaint_id
        )
        if not candidates:
            return DuplicateMatch(
                is_duplicate=False,
                similarity_score=0.0,
                reason="No existing non-terminal complaint to compare against.",
            )

        # Deterministic best: strict ">" and a stable candidate order mean ties
        # always resolve to the earliest-created, lowest-id complaint.
        best_candidate: Complaint | None = None
        best_score = 0.0
        for candidate in candidates:
            candidate_tokens = self._meaningful_tokens(
                f"{candidate.title} {candidate.description}"
            )
            score = jaccard(new_tokens, candidate_tokens)
            if score > best_score:
                best_candidate = candidate
                best_score = score

        if best_candidate is None:
            # Every candidate scored 0.0 — nothing shares meaningful words.
            return DuplicateMatch(
                is_duplicate=False,
                similarity_score=0.0,
                reason=(
                    f"Best Jaccard similarity was 0.000 "
                    f"(threshold {self.threshold:.3f}) — below threshold."
                ),
            )
        duplicate = best_score >= self.threshold
        reason = (
            f"Most similar complaint #{best_candidate.ticket_number} has "
            f"Jaccard similarity {best_score:.3f} "
            f"(threshold {self.threshold:.3f}) — "
            f"{'flagged as duplicate' if duplicate else 'below threshold'}."
        )
        return DuplicateMatch(
            is_duplicate=duplicate,
            similarity_score=round(best_score, 3),
            matched_complaint_id=best_candidate.id if duplicate else None,
            reason=reason,
        )

    # --- helpers ----------------------------------------------------------

    @staticmethod
    def _meaningful_tokens(text: str) -> set[str]:
        """Tokens minus stopwords (single-char tokens add no signal either)."""
        return {t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1}

    @staticmethod
    def _candidates(
        db: Session,
        *,
        category_id: uuid.UUID | None,
        exclude_complaint_id: uuid.UUID | None,
    ) -> list[Complaint]:
        """Non-terminal complaints, same category when known, never self."""
        stmt = select(Complaint).where(Complaint.status.in_(ACTIVE_STATUSES))
        if category_id is not None:
            stmt = stmt.where(Complaint.category_id == category_id)
        if exclude_complaint_id is not None:
            stmt = stmt.where(Complaint.id != exclude_complaint_id)
        stmt = stmt.order_by(Complaint.created_at.asc(), Complaint.id.asc())
        return list(db.scalars(stmt).all())
