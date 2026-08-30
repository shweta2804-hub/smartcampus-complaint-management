"""Phase 6 tests — storage providers.

Covers the mandated matrix: a 1 MB fixture roundtrips through LocalStorage with
sha256 verification, filenames are sanitised so no client input becomes a
filesystem path, missing objects raise the contract exception, the factory
selects the configured provider, and (when a S3-compatible endpoint such as the
dev MinIO container is available) the S3 provider round-trips too.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from app.core.config import settings
from app.providers.storage.base import StorageError, StorageObjectNotFound
from app.providers.storage.factory import get_storage_service
from app.providers.storage.local import LocalStorage
from app.providers.storage.s3 import S3Storage


@pytest.fixture
def local_root(tmp_path) -> Path:
    return tmp_path / "uploads"


def _random_bytes(size: int) -> bytes:
    return os.urandom(size)


def test_local_storage_roundtrip_sha256_verified(local_root):
    """1 MB fixture uploads, downloads, and sha256 verifies unchanged."""
    storage = LocalStorage(local_root)
    content = _random_bytes(1_000_000)

    stored = storage.upload(
        "proof.png", content, "image/png", prefix="complaints/demo-id"
    )

    assert stored.content_type == "image/png"
    assert stored.size == len(content)
    assert stored.sha256 == hashlib.sha256(content).hexdigest()
    assert stored.object_key.startswith("complaints/demo-id/")
    assert (local_root / stored.object_key).is_file()

    downloaded = storage.download(stored.object_key)
    assert downloaded == content
    assert hashlib.sha256(downloaded).hexdigest() == stored.sha256


def test_local_storage_object_key_never_uses_client_path(local_root):
    """Directory-style filenames are rejected from the on-disk key."""
    storage = LocalStorage(local_root)
    content = b"\x89PNG\r\n\x1a\npayload"

    stored = storage.upload(
        "../../etc/passwd.png", content, "image/png", prefix="complaints/demo-id"
    )

    # The key lives entirely under the storage root.
    resolved = (local_root / stored.object_key).resolve()
    assert resolved.is_relative_to(local_root.resolve())
    assert ".." not in stored.object_key.split("/")
    # The user-supplied basename is kept for display only.
    assert resolved.name == "passwd.png"


def test_local_storage_unsafe_prefix_rejected(local_root):
    storage = LocalStorage(local_root)
    with pytest.raises(StorageError):
        storage.upload("a.png", b"x", "image/png", prefix="../../escape")


def test_local_storage_download_missing_raises_contract_error(local_root):
    storage = LocalStorage(local_root)
    with pytest.raises(StorageObjectNotFound):
        storage.download("complaints/does-not-exist.png")


def test_local_storage_delete_removes_file(local_root):
    storage = LocalStorage(local_root)
    stored = storage.upload("a.txt", b"hello", "text/plain", prefix="c")
    path = local_root / stored.object_key
    assert path.is_file()

    storage.delete(stored.object_key)
    assert not path.exists()
    # Deleting a missing object is a no-op, not an error.
    storage.delete(stored.object_key)


def test_factory_selects_local_provider(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "storage_provider", "local")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "uploads"))
    assert isinstance(get_storage_service(), LocalStorage)


def test_factory_selects_s3_provider(monkeypatch):
    # Only the type is asserted here — real S3 behaviour is covered by
    # test_s3_storage_roundtrip against MinIO when configured.
    monkeypatch.setattr(settings, "storage_provider", "s3")
    monkeypatch.setattr(settings, "storage_bucket", "smartcampus-uploads-test")
    assert isinstance(get_storage_service(), S3Storage)


def test_factory_rejects_unknown_provider(monkeypatch):
    monkeypatch.setattr(settings, "storage_provider", "ftp")
    with pytest.raises(ValueError):
        get_storage_service()


def test_s3_storage_roundtrip_against_minio():
    """S3 provider round-trip against an S3-compatible endpoint (MinIO).

    Skips when the endpoint is not configured. To run it:
      docker compose up -d minio          # project compose 'storage' profile
      set TEST_S3_ENDPOINT=http://localhost:9000
    """
    endpoint = os.environ.get("TEST_S3_ENDPOINT")
    access_key = os.environ.get("TEST_S3_ACCESS_KEY", "smartcampus")
    secret_key = os.environ.get("TEST_S3_SECRET_KEY", "smartcampus-secret")
    bucket = os.environ.get("TEST_S3_BUCKET", "smartcampus-attachments-test")
    if not endpoint:
        pytest.skip("TEST_S3_ENDPOINT not set — S3 provider test skipped.")

    storage = S3Storage(
        bucket,
        endpoint_url=endpoint,
        access_key=access_key,
        secret_key=secret_key,
    )
    content = _random_bytes(1_000_000)

    stored = storage.upload(
        "proof.pdf", content, "application/pdf", prefix="complaints/demo-id"
    )
    assert stored.sha256 == hashlib.sha256(content).hexdigest()
    assert storage.download(stored.object_key) == content
    storage.delete(stored.object_key)