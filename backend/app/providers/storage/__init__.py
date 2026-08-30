"""Storage providers (Phase 6).

- :class:`StorageService` — the ABC the rest of the app depends on.
- :class:`LocalStorage` — files on the local disk (development default).
- :class:`S3Storage`    — any S3-compatible object store (cloud / MinIO).
- :func:`get_storage_service` — factory reading ``STORAGE_PROVIDER`` from settings.

Only object metadata is ever persisted in the database; the binary payload
lives in the provider (ARCHITECTURE.md §6.1).
"""