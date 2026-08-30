"""Rule-based priority engine (Phase 8).

Explainable scoring, in order:

1. **Severity points** — the reporter-chosen ``SmartSeverity`` is worth 0/1/2/3
   (LOW … CRITICAL).
2. **Urgency bonus** — +2 when urgency keywords (``urgent``, ``emergency``,
   ``fire``, …) appear in the complaint text.
3. **Category risk** — +2 for safety-critical categories (HOSTEL,
   INFRASTRUCTURE, LABORATORY), +1 for any other recognised category, 0 when
   no category is known.
4. **Scale bonus** — +1 when ``affected_users_count >= 10`` and +2 when
   ``>= 100``.

The four sub-scores are summed into a single **total score**, which maps to
a priority tier:

``<= 1 → LOW``, ``2–3 → MEDIUM``, ``4–6 → HIGH``, ``>= 7 → CRITICAL``.

The engine only **adds up small integers** — no floating point, no ML, no
hidden weights — so every decision is easy to walk through in a viva:
"severity HIGH (2) + urgency bonus (2) + lab safety category (2) = 6 → HIGH".

It reuses :func:`app.utils.text.normalize` and :func:`app.utils.text.tokenize`
from Phase 7 and accepts a Phase 7 ``category_code`` so it never re-runs the
classifier's keyword-voting logic.
"""

from __future__ import annotations

from dataclasses import asdict

from app.models.enums import SmartPriority, SmartSeverity
from app.smart.base import PriorityResult
from app.utils.text import normalize, tokenize

# --- Severity mapping ------------------------------------------------------
# Direct lookup table — trivial to explain: "the reporter told us how bad it is".
_SEVERITY_POINTS: dict[SmartSeverity, int] = {
    SmartSeverity.LOW: 0,
    SmartSeverity.MEDIUM: 1,
    SmartSeverity.HIGH: 2,
    SmartSeverity.CRITICAL: 3,
}

# --- Urgency keywords ------------------------------------------------------
# Single-word and multi-word phrases; multi-word ones are checked as substrings
# of the normalized text, single ones against the token set.
_URGENCY_KEYWORDS: list[str] = [
    "urgent", "immediately", "emergency", "asap", "serious", "seriously",
    "dangerous", "fire", "flooding", "flood", "electric shock", "danger",
    "critical", "right now",
]

# Safety-critical categories — issues here can affect physical safety.
_SAFETY_RISK_CATEGORIES: set[str] = {"HOSTEL", "INFRASTRUCTURE", "LABORATORY"}

# Score thresholds — tuned so each tier needs a meaningful signal.
_LOW_MAX = 1
_MEDIUM_MAX = 3
_HIGH_MAX = 6
# 7+ → CRITICAL


class PriorityEngine:
    """Deterministic, explainable complaint-priority scorer.

    No external dependencies, no ML — just addition of small integers.
    """

    def compute_priority(
        self,
        title: str,
        description: str,
        severity: SmartSeverity,
        affected_users_count: int,
        category_code: str | None = None,
    ) -> PriorityResult:
        """Score a complaint and return a fully-explained :class:`PriorityResult`."""
        text = normalize(f"{title} {description}")
        words = set(tokenize(text))

        severity_score = float(_severity_points(severity))
        urgency_score, urgency_matched = _urgency_bonus(text, words)
        category_risk_score = float(_category_risk(category_code))
        scale_score = float(_scale_bonus(affected_users_count))

        score = severity_score + urgency_score + category_risk_score + scale_score
        priority = _score_to_priority(score)

        explanation = (
            f"severity={severity.value} ({severity_score}), "
            f"urgency={', '.join(sorted(urgency_matched)) or 'none'} (+{urgency_score}), "
            f"category_risk={category_code or 'none'} (+{category_risk_score}), "
            f"scale={affected_users_count} users (+{scale_score}) "
            f"-> total={score} -> {priority.value}"
        )

        return PriorityResult(
            priority=priority,
            score=score,
            severity_score=severity_score,
            urgency_score=urgency_score,
            category_risk_score=category_risk_score,
            scale_score=scale_score,
            urgency_matched=sorted(urgency_matched),
            explanation=explanation,
        )

    @staticmethod
    def to_elements(result: PriorityResult) -> dict:
        """Serialise a result to the JSONB ``priority_elements`` column shape."""
        d = asdict(result)
        d["priority"] = result.priority.value
        return d


# --- helpers ---------------------------------------------------------------


def _severity_points(severity: SmartSeverity) -> int:
    return _SEVERITY_POINTS.get(severity, 1)


def _urgency_bonus(text: str, words: set[str]) -> tuple[float, set[str]]:
    """Return (bonus, matched_keywords). +2 if any urgency keyword is present."""
    matched: set[str] = set()
    for kw in _URGENCY_KEYWORDS:
        if " " in kw:
            if kw in text:
                matched.add(kw)
        else:
            if kw in words:
                matched.add(kw)
    return (2.0 if matched else 0.0), matched


def _category_risk(category_code: str | None) -> int:
    """+2 for safety-critical categories, +1 for any other known category."""
    if not category_code:
        return 0
    if category_code in _SAFETY_RISK_CATEGORIES:
        return 2
    return 1  # any other seeded category — standard maintenance risk


def _scale_bonus(affected_users_count: int) -> int:
    """More people affected → higher priority."""
    if affected_users_count >= 100:
        return 2
    if affected_users_count >= 10:
        return 1
    return 0


def _score_to_priority(score: float) -> SmartPriority:
    """Map the integer-friendly score to a priority tier."""
    if score <= _LOW_MAX:
        return SmartPriority.LOW
    if score <= _MEDIUM_MAX:
        return SmartPriority.MEDIUM
    if score <= _HIGH_MAX:
        return SmartPriority.HIGH
    return SmartPriority.CRITICAL