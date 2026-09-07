"""Smart Engine package (Phases 7–10).

The Smart Engine is a set of deterministic, rule-based, explainable modules —
no ML, no external AI APIs — each isolated behind a tiny interface so a future
ML/LLM implementation can be swapped in without touching the rest of the app
(ARCHITECTURE.md section 7):

- Phase 7  classification  → :mod:`rule_based_classifier`
- Phase 8  priority        → :mod:`priority_engine`
- Phase 9  routing+assign  → :mod:`routing_engine`, :mod:`assignment_engine`
- Phase 10 duplicates      → :mod:`duplicate_detector`
"""
