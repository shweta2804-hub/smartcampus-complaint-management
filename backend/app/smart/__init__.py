"""Smart Engine package (Phase 7).

The classification module is the first Smart Engine capability. It is a
deterministic, rule-based, explainable matcher — no ML, no external AI APIs —
kept isolated behind a tiny :class:`Classifier` interface so a future
ML/LLM implementation can be swapped in without touching the rest of the app
(ARCHITECTURE.md section 7).
"""