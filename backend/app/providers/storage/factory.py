"""Storage factory — selects the implementation from STORAGE_PROVIDER (Phase 6).

Application code (routes, worker) calls ``get_storage_service()`` and uses the
:class:`StorageService` ABC; it never knows which provider is behind it.
"""

from __future__ import annotations

from app.core.config import settings
from app.providers.storage.base import StorageService
from app.providers.storage.local import LocalStorage
from app.providers.storage.s3 import S3Storage


def get_storage_service() -> StorageService:
    """Build the storage implementation configured by ``STORAGE_PROVIDER``."""
    provider = settings.storage_provider.strip().lower()
    if provider == "local":
        return LocalStorage(root=settings.storage_dir)
    if provider == "s3":
        return S3Storage(
            bucket=settings.storage_bucket,
            region=settings.storage_region or None,
            endpoint_url=settings.storage_endpoint_url or None,
            access_key=settings.storage_access_key or None,
            secret_key=settings.storage_secret_key or None,
        )
    raise ValueError(
        f"Unknown STORAGE_PROVIDER {settings.storage_provider!r} "
        "(expected 'local' or 's3')."
    )


__all__ = ["StorageService", "get_storage_service"]