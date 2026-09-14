"""Background worker package (Phase 12).

Redis queue consumer that dispatches jobs (SLA escalation sweep, health ping)
to handlers in :mod:`app.worker.jobs`. Run as::

    python -m app.worker.worker
"""
