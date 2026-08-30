"""Provider abstraction layer (ARCHITECTURE.md §6).

Each provider domain (storage, queue, email) follows the same pattern:
an ABC in ``providers/<domain>/base.py``, one class per implementation, and a
factory that selects the implementation from ``Settings`` — application code
depends only on the ABC.
"""