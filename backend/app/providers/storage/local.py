"""Filesystem-backed StorageService (development default, Phase 6).

Files are written under a configurable root directory (`STORAGE_DIR`). Object
keys are server-generated UUIDs — the original filename is only kept in the
database metadata — so no client input ever becomes a filesystem path.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from app.providers.storage.base import (
    StorageError,
    StorageObjectNotFound,
    StorageService,
    StoredObject,
)

# Strip characters that are dangerous or simply not portable across OSes
# (the sanitised name is display-only; the on-disk key never contains it).
_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*]')
_MAX_FILENAME_LENGTH = 200


def _safe_file_name(filename: str) -> str:
    """Keep only a short, portable, extension-carrying basename for metadata."""
    name = Path(filename).name  # drop any directory components (both separators)
    name = _UNSAFE_FILENAME_CHARS.sub("_", name)
    name = "".join(ch for ch in name if ch.isprintable())
    name = name.strip(" .")
    if not name:
        raise StorageError("Refusing an empty filename.")
    return name[:_MAX_FILENAME_LENGTH]


class LocalStorage(StorageService):
    """Stores objects under ``root`` on the local filesystem."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def _resolve(self, object_key: str) -> Path:
        """Map a server-generated key to a path, refusing any escape."""
        target = (self.root / object_key).resolve()
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise StorageError("Object key escapes the storage root.") from exc
        return target

    def upload(
        self,
        filename: str,
        content: bytes,
        content_type: str,
        *,
        prefix: str,
    ) -> StoredObject:
        safe_name = _safe_file_name(filename)
        # Server-generated key: UUID directory keeps every upload unique and
        # makes the stored name fully independent from the user's filename.
        object_key = f"{prefix}/{uuid.uuid4().hex}/{safe_name}"

        # Object keys are generated in Python, not read from any client input,
        # but the exact prefix must never reach the filesystem (safe here: the
        # API always passes the complaint UUID).
        for part in object_key.split("/"):
            if part in ("", ".", ".."):
                raise StorageError("Refusing an unsafe object key.")

        path = self._resolve(object_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return StoredObject(
            object_key=object_key,
            url=None,  # downloads go through the authenticated app route
            size=len(content),
            content_type=content_type,
            sha256=hashlib.sha256(content).hexdigest(),
        )

    def download(self, object_key: str) -> bytes:
        path = self._resolve(object_key)
        if not path.is_file():
            raise StorageObjectNotFound(f"No stored object at {object_key!r}.")
        return path.read_bytes()

    def delete(self, object_key: str) -> None:
        path = self._resolve(object_key)
        path.unlink(missing_ok=True)