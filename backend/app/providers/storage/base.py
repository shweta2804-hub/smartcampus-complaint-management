"""StorageService abstraction (ARCHITECTURE.md §6.1, Phase 6).

The contract is deliberately tiny: upload / download / delete an object
identified by a server-generated ``object_key`` (never a client-supplied
path). ``StoredObject`` carries the metadata that is safe to persist in the
``complaint_attachments`` row — object key, size, content type, sha256.

Methods are synchronous: every project route is a synchronous FastAPI ``def``
and the API layer validates files fully before a single byte reaches storage.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass


@dataclass(frozen=True)
class StoredObject:
    """Metadata returned by :meth:`StorageService.upload` (persisted as-is)."""

    object_key: str
    url: str | None
    size: int
    content_type: str
    sha256: str


class StorageError(Exception):
    """Base class for storage-provider failures."""


class StorageObjectNotFound(StorageError):
    """Raised when ``download``/``delete`` cannot find the stored object."""


class StorageService(abc.ABC):
    """Provider-independent object store (local disk / S3-compatible)."""

    @abc.abstractmethod
    def upload(
        self,
        filename: str,
        content: bytes,
        content_type: str,
        *,
        prefix: str,
    ) -> StoredObject:
        """Persist ``content`` under a server-generated key inside ``prefix``."""

    @abc.abstractmethod
    def download(self, object_key: str) -> bytes:
        """Return the stored bytes for ``object_key``."""

    @abc.abstractmethod
    def delete(self, object_key: str) -> None:
        """Remove the stored object (no-op when it does not exist)."""