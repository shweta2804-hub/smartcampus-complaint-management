"""S3-compatible StorageService (cloud / MinIO provider, Phase 6).

Uses boto3 against any S3-compatible endpoint — plain AWS S3 in production, or
a local MinIO container in development tests. The endpoint URL, bucket, region
and credentials all come from ``Settings`` (env), so switching storage is a
configuration change, never a code change (ARCHITECTURE.md §6.4).

``boto3`` is imported lazily so deployments that only run the ``local``
provider never need it installed.
"""

from __future__ import annotations

import hashlib
import uuid

from app.providers.storage.base import (
    StorageError,
    StorageObjectNotFound,
    StorageService,
    StoredObject,
)


class S3Storage(StorageService):
    def __init__(
        self,
        bucket: str,
        *,
        region: str | None = None,
        endpoint_url: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
    ):
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover - depends on install
            raise StorageError(
                "The 's3' storage provider requires boto3. "
                "Install it with `pip install boto3` (it is part of "
                "requirements.txt) or set STORAGE_PROVIDER=local."
            ) from exc

        if not bucket:
            raise StorageError("S3 storage requires STORAGE_BUCKET.")
        kwargs = {}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        if access_key and secret_key:
            kwargs["aws_access_key_id"] = access_key
            kwargs["aws_secret_access_key"] = secret_key
        if region:
            kwargs["region_name"] = region

        self._bucket = bucket
        self._client = boto3.client("s3", **kwargs)

    def _ensure_bucket(self) -> None:
        """Create the bucket once if it does not exist yet (dev/MinIO friendly)."""
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception:  # noqa: BLE001 - provider raises many client/service types
            try:
                self._client.create_bucket(Bucket=self._bucket)
            except Exception as exc:  # noqa: BLE001
                raise StorageError(f"Cannot access bucket {self._bucket!r}.") from exc

    def upload(
        self,
        filename: str,
        content: bytes,
        content_type: str,
        *,
        prefix: str,
    ) -> StoredObject:
        self._ensure_bucket()
        object_key = f"{prefix}/{uuid.uuid4().hex}"
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=object_key,
                Body=content,
                ContentType=content_type or "application/octet-stream",
            )
        except Exception as exc:  # noqa: BLE001
            raise StorageError("S3 upload failed.") from exc
        return StoredObject(
            object_key=object_key,
            url=None,  # downloads go through the authenticated app route
            size=len(content),
            content_type=content_type,
            sha256=hashlib.sha256(content).hexdigest(),
        )

    def download(self, object_key: str) -> bytes:
        try:
            response = self._client.get_object(
                Bucket=self._bucket, Key=object_key
            )
            return response["Body"].read()
        except Exception as exc:  # noqa: BLE001
            if "NoSuchKey" in str(exc):
                raise StorageObjectNotFound(
                    f"No stored object at {object_key!r}."
                ) from exc
            raise StorageError("S3 download failed.") from exc

    def delete(self, object_key: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=object_key)
        except Exception as exc:  # noqa: BLE001
            raise StorageError("S3 delete failed.") from exc