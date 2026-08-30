"""Lightweight text utilities for the Smart Engine (Phase 7).

Deliberately simple: lowercase, strip punctuation, collapse whitespace,
tokenize into words. No stemming, no NLP libraries — the rule-based classifier
only needs clean word tokens to count keyword matches, and this file must stay
trivially explainable in a viva.
"""

from __future__ import annotations

import re

# Anything that is not a letter, digit, or hyphen is treated as a separator.
_WORD_RE = re.compile(r"[^a-z0-9-]+")


def normalize(text: str) -> str:
    """Lowercase, strip surrounding whitespace and collapse runs of spaces."""
    return " ".join(text.lower().split())


def tokenize(text: str) -> list[str]:
    """Split normalized text into plain word tokens (no stemming)."""
    return [t for t in _WORD_RE.split(normalize(text)) if t]