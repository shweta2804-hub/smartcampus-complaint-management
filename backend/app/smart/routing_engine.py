"""Deterministic category → department routing (Phase 9).

The routing rule is the one the database already models: every complaint
category carries a ``default_department_id`` (see ``app/db/seed.py``), so the
engine simply makes that decision *explicit and explainable*:

1. If the complaint's category has a configured default department → route
   there.
2. If there is no category (or it has no default) → route to the seeded
   "General" department (``OTHER``) so nothing is ever left unrouted.

No ML, no external services — the outcome is a pure function of its inputs,
which makes the behaviour trivial to demonstrate in a viva.
"""

from __future__ import annotations

from app.smart.base import RoutingResult

# Natural key of the seeded fallback department ("General" in app/db/seed.py).
FALLBACK_DEPARTMENT_CODE = "OTHER"

# Rule names recorded on the result so callers/audits can see why a route won.
RULE_CATEGORY_DEFAULT = "CATEGORY_DEFAULT"
RULE_NO_CATEGORY_FALLBACK = "NO_CATEGORY_FALLBACK"


class RoutingEngine:
    """Pure decision-maker: complaint category → target department code.

    The engine never touches the database and never invents a department: the
    caller passes the category's configured default department code (resolved
    from the DB) and only seeded department codes can come back.
    """

    def route(
        self,
        *,
        category_code: str | None,
        default_department_code: str | None,
    ) -> RoutingResult:
        """Resolve the target department code for a complaint.

        ``default_department_code=None`` means "no category, or the category
        has no configured default department" and triggers the fallback.
        """
        if default_department_code is not None:
            return RoutingResult(
                department_code=default_department_code,
                rule=RULE_CATEGORY_DEFAULT,
                reason=(
                    f"Category '{category_code}' is configured to route to "
                    f"department '{default_department_code}'."
                ),
            )
        return RoutingResult(
            department_code=FALLBACK_DEPARTMENT_CODE,
            rule=RULE_NO_CATEGORY_FALLBACK,
            reason=(
                "Complaint has no category (or its category has no default "
                f"department), so it falls back to the General department "
                f"('{FALLBACK_DEPARTMENT_CODE}')."
                + (f" Offending category: '{category_code}'." if category_code else "")
            ),
        )
