"""Attachment download endpoint (Phase 6).

The authenticated download route is the *only* way clients read attachment
bytes — files never get a public URL (ARCHITECTURE.md §6.1: ``url=None`` on
every :class:`StoredObject`). Object-level access control reuses the complaint
visibility rules from the complaints module, so a user can only download an
attachment for a complaint they are allowed to view.
"""

from __future__ import annotations

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

# Shared complaint-level authz helpers (module-internal but intentionally
# reused — the attachment belongs to a complaint, so visibility is the same).
from app.api.v1.complaints import _ensure_view, _get_complaint
from app.api.v1.dependencies import require_authenticated_user
from app.db.session import get_db
from app.models.complaint import ComplaintAttachment
from app.models.identity import User
from app.providers.storage.base import StorageError, StorageObjectNotFound
from app.providers.storage.factory import get_storage_service

router = APIRouter(prefix="/attachments", tags=["attachments"])


@router.get("/{attachment_id}/download")
def download_attachment(
    attachment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current: User = Depends(require_authenticated_user),
) -> Response:
    """Return the stored bytes of an attachment (RBAC-scoped to the complaint)."""
    attachment = db.get(ComplaintAttachment, attachment_id)
    if attachment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found."
        )

    # Same object-level access control as the owning complaint: a user who may
    # not view the complaint cannot download its attachments (403, never a leak).
    complaint = _get_complaint(db, attachment.complaint_id)
    _ensure_view(current, complaint)

    try:
        content = get_storage_service().download(attachment.object_key)
    except StorageObjectNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The stored file for this attachment is missing.",
        ) from exc
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Attachment storage is unavailable.",
        ) from exc

    filename = quote(attachment.file_name)
    headers = {
        "Content-Disposition": (
            f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
        )
    }
    return Response(
        content=content,
        media_type=attachment.content_type,
        headers=headers,
    )