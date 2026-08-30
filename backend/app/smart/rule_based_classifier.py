"""Rule-based complaint classifier (Phase 7).

Explainable pipeline, in order:

1. ``normalize`` — lowercase, strip punctuation, collapse whitespace.
2. ``tokenize`` — split into plain word tokens (no stemming/ML).
3. ``vote`` — for every category keyword rule, count how many of its keywords
   appear in the complaint words. A keyword with spaces ("air conditioner")
   is checked as a substring of the normalized text, not just a single word.
4. ``winner`` — the category with the most matched keywords wins. Ties are
   broken by the order categories appear in the YAML (a stable, explainable
   rule). Common filler words alone can never decide a winner.
5. ``confidence`` — ``winner_hits / total_words``. Sparse text scores lower;
   a dense keyword-rich complaint scores near 1.0. "no match" ⇒ 0.0.
6. ``extract`` — simple regexes pull out a short *issue* (the noun near
   "not working"/"broken") and a *location* ("D204", "room 12", "hostel").

The keyword rules live in ``smart/data/categories.yaml`` and map to the seeded
complaint-category codes — the classifier never invents categories.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

import yaml

from app.smart.base import ClassificationResult, Classifier
from app.utils.text import normalize, tokenize

_RULES_FILE = Path(__file__).with_name("data") / "categories.yaml"


@functools.lru_cache(maxsize=1)
def _load_rules() -> dict:
    """Load the keyword rule file once per process (contents are static)."""
    with _RULES_FILE.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def category_display_name(category_code: str | None) -> str | None:
    """Display name for a category code, from the rule data (``None`` if absent)."""
    if category_code is None:
        return None
    section = _load_rules()["categories"].get(category_code)
    return section.get("name") if section else None


class RuleBasedClassifier(Classifier):
    """Deterministic keyword-voting classifier (see module docstring)."""

    def __init__(self, rules: dict | None = None):
        rules = rules or _load_rules()
        self.category_keywords: dict[str, list[str]] = {
            code: section.get("keywords", [])
            for code, section in rules["categories"].items()
        }
        self.common_keywords: set[str] = set(rules.get("_common", []))
        self.issue_patterns: list[re.Pattern] = [
            re.compile(p) for p in rules["extraction"]["issue_patterns"]
        ]
        self.location_patterns: list[re.Pattern] = [
            re.compile(p) for p in rules["extraction"]["location_patterns"]
        ]

    # --- public API -------------------------------------------------------

    def classify(self, title: str, description: str) -> ClassificationResult:
        text = normalize(f"{title} {description}")
        words = tokenize(text)
        if not words:
            return ClassificationResult(category_code=None, confidence=0.0)

        hits = self._count_keyword_hits(text, words)
        if not hits:  # nothing matched — no winner, confidence 0
            return ClassificationResult(
                category_code=None,
                confidence=0.0,
                issue=self._extract_issue(text),
                location=self._extract_location(text),
            )

        # Winner = category with the most keyword hits (stable tie-break via
        # the YAML order in `self.category_keywords`).
        winner, winner_hits = max(hits.items(), key=lambda kv: (kv[1], -list(self.category_keywords).index(kv[0])))
        confidence = self._confidence(len(winner_hits), len(words))
        return ClassificationResult(
            category_code=winner,
            confidence=confidence,
            matched_keywords=sorted(hits[winner]),
            issue=self._extract_issue(text),
            location=self._extract_location(text),
        )

    # --- scoring helpers --------------------------------------------------

    def _count_keyword_hits(self, text: str, words: list[str]) -> dict[str, set[str]]:
        """Return ``{category_code: set(matched keywords)}``."""
        results: dict[str, set[str]] = {}
        for category, keywords in self.category_keywords.items():
            for keyword in keywords:
                if self._keyword_in(keyword, text, words):
                    results.setdefault(category, set()).add(keyword)
        return results

    def _keyword_in(self, keyword: str, text: str, words: list[str]) -> bool:
        """Multi-word keywords match as a substring of normalized text; single
        words must appear as an exact token (so 'in' doesn't match 'internet')."""
        if " " in keyword:
            return keyword in text
        return keyword in words

    def _confidence(self, winner_hits: int, total_words: int) -> float:
        """Fraction of all scanned words that matched the winner's keywords.

        An intuitive, presentation-friendly number: "10 out of 24 words came
        from the winning category's dictionary".
        """
        if total_words == 0:
            return 0.0
        return round(min(winner_hits / total_words, 1.0), 3)

    # --- entity/location extraction ----------------------------------------

    def _extract_issue(self, text: str) -> str | None:
        for pattern in self.issue_patterns:
            match = pattern.search(text)
            if match:
                return match.group(1)
        return None

    def _extract_location(self, text: str) -> str | None:
        for pattern in self.location_patterns:
            match = pattern.search(text)
            if match:
                return match.group(1) or match.group(0)
        return None