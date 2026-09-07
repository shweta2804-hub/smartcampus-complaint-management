"""Deterministic staff assignment (Phase 9).

Strategy (easy to explain in a viva):

1. Candidates: every *active* STAFF user of the routed department (built by
   the assignment service from the DB — the engine itself is pure).
2. Pick the candidate with the **lowest number of open assigned complaints**
   (workload balancing).
3. Tie-break: smallest user id (string form) — stable, independent of DB
   ordering or insertion order.
4. No candidates at all → ``assignee_id is None``; the service layer turns
   that into a clear 409 for the API client.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.smart.base import AssignmentResult

# Rule names recorded on the result for explanation/audit purposes.
RULE_LOWEST_WORKLOAD = "LOWEST_WORKLOAD"
RULE_NO_ELIGIBLE_STAFF = "NO_ELIGIBLE_STAFF"


@dataclass(frozen=True)
class StaffCandidate:
    """One eligible staff member and their current open-complaint count."""

    user_id: uuid.UUID
    full_name: str
    open_count: int


class AssignmentEngine:
    """Pure decision-maker: candidate staff → chosen assignee."""

    def select(self, candidates: list[StaffCandidate]) -> AssignmentResult:
        """Pick the least-busy candidate; ties break on the smallest user id."""
        if not candidates:
            return AssignmentResult(
                assignee_id=None,
                full_name=None,
                open_count=None,
                rule=RULE_NO_ELIGIBLE_STAFF,
                reason="No active STAFF user exists in the routed department.",
            )

        # (open_count, user_id) ordering = lowest workload first, then the
        # stable id tie-break. min() over a plain list keeps this O(n).
        winner = min(candidates, key=lambda c: (c.open_count, str(c.user_id)))
        tied = sum(1 for c in candidates if c.open_count == winner.open_count)

        reason = (
            f"'{winner.full_name}' has the lowest open workload "
            f"({winner.open_count} open complaints)."
        )
        if tied > 1:
            reason += (
                f" {tied} staff members tie on that count, so the smallest "
                "user id breaks the tie deterministically."
            )
        return AssignmentResult(
            assignee_id=winner.user_id,
            full_name=winner.full_name,
            open_count=winner.open_count,
            rule=RULE_LOWEST_WORKLOAD,
            reason=reason,
        )
