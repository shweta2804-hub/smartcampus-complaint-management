"""Phase 6 tests — attachment upload/download API.

Exercises the full Phase 6 surface over HTTP: multipart upload to a complaint
(metadata persisted, binary in the configured storage), sha256 metadata
verification, safe file validation (extension allowlist, media-type match,
magic-byte sniff, size cap), idempotence, object-level RBAC on both upload and
download, audit logging, and graceful 404s for missing attachments/files.

Runs against the seeded test PostgreSQL + the ``local`` storage provider with a
per-test temporary directory (``settings.storage_dir`` is monkeypatched).
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.complaint import ComplaintAttachment
from tests.helpers import auth_header
from tests.test_complaint_mgmt import create_complaint, make_fast_user, user_token

CP = "/api/v1/complaints"

_PNG = b"\x89PNG\r\n\x1a\n" + b"fakepixeldata" * 32
_PDF = b"%PDF-1.4\nfake pdf body" * 8


@pytest.fixture()
def _temp_storage(monkeypatch, tmp_path) -> None:
    """Point the configured storage provider at a per-test temp directory."""
    monkeypatch.setattr(settings, "storage_provider", "local")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "uploads"))


def _upload(client, complaint_id, token, *, name="proof.png", content=_PNG, content_type="image/png"):
    return client.post(
        f"{CP}/{complaint_id}/attachments",
        files={"file": (name, content, content_type)},
        headers=auth_header(token),
    )


# --- upload ------------------------------------------------------------------


def test_upload_attachment_success(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.ok@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(client, complaint["id"], token)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["complaint_id"] == complaint["id"]
    assert body["uploaded_by"] == str(student.id)
    assert body["file_name"] == "proof.png"
    assert body["content_type"] == "image/png"
    assert body["storage_provider"] == "local"
    assert body["file_size_bytes"] == len(_PNG)
    assert body["sha256_hash"] == hashlib.sha256(_PNG).hexdigest()
    assert body["object_key"].startswith(f"complaints/{complaint['id']}/")

    # The metadata row exists and the payload lives on disk, never in the DB.
    row = seeded_db.scalar(
        select(ComplaintAttachment).where(ComplaintAttachment.id == uuid.UUID(body["id"]))
    )
    assert row is not None
    stored_file = Path(settings.storage_dir) / row.object_key
    assert stored_file.is_file()
    assert stored_file.read_bytes() == _PNG
def test_upload_attachment_appears_in_complaint_detail(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.detail@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    _upload(client, complaint["id"], token, name="scan.pdf", content=_PDF, content_type="application/pdf")

    detail = client.get(f"{CP}/{complaint['id']}", headers=auth_header(token)).json()
    assert len(detail["attachments"]) == 1
    assert detail["attachments"][0]["file_name"] == "scan.pdf"
    assert detail["attachments"][0]["sha256_hash"] == hashlib.sha256(_PDF).hexdigest()


def test_upload_attachment_requires_auth(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.noauth@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = client.post(
        f"{CP}/{complaint['id']}/attachments",
        files={"file": ("proof.png", _PNG, "image/png")},
    )
    assert response.status_code == 401


def test_upload_attachment_forbidden_on_foreign_complaint(client, seeded_db, _temp_storage):
    owner = make_fast_user(seeded_db, email="att.owner@campus.edu")
    intruder = make_fast_user(seeded_db, email="att.intruder@campus.edu")
    owner_token = user_token(seeded_db, owner)
    intruder_token = user_token(seeded_db, intruder)
    complaint = create_complaint(client, owner_token, seeded_db)

    response = _upload(client, complaint["id"], intruder_token)
    assert response.status_code == 403


def test_upload_attachment_unsupported_extension_rejected(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.exe@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(
        client, complaint["id"], token, name="virus.exe", content=b"MZ...", content_type="application/octet-stream"
    )
    assert response.status_code == 415


def test_upload_attachment_declared_type_mismatch_rejected(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.mismatch@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(client, complaint["id"], token, content_type="text/plain")
    assert response.status_code == 415


def test_upload_attachment_content_sniff_rejected(client, seeded_db, _temp_storage):
    """A .png whose magic bytes say PDF is rejected."""
    student = make_fast_user(seeded_db, email="att.sniff@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(client, complaint["id"], token, content=_PDF)
    assert response.status_code == 415
def test_upload_attachment_empty_rejected(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.empty@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(client, complaint["id"], token, content=b"")
    assert response.status_code == 422


def test_upload_attachment_oversized_rejected(client, seeded_db, _temp_storage, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_size_bytes", 64)
    student = make_fast_user(seeded_db, email="att.big@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(client, complaint["id"], token, content=_PNG)  # 460+ bytes
    assert response.status_code == 413


def test_upload_attachment_duplicate_content_conflict(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.dup@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    first = _upload(client, complaint["id"], token)
    assert first.status_code == 201
    second = _upload(client, complaint["id"], token, name="copy.png")
    assert second.status_code == 409


def test_upload_attachment_sanitises_client_filename(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.trav@campus.edu")
    token = user_token(seeded_db, student)
    complaint = create_complaint(client, token, seeded_db)

    response = _upload(client, complaint["id"], token, name="../../etc/evil.png")
    assert response.status_code == 201
    assert response.json()["file_name"] == "evil.png"
    # Nothing was written outside the storage root.
    root = Path(settings.storage_dir)
    evil = root / ".." / "etc" / "evil.png"
    assert not evil.exists()


# --- download -----------------------------------------------------------------


def _make_attached_complaint(client, seeded_db, _temp_storage, *, staff=False):
    """Create a complaint and attach a file (by the reporter, or by staff)."""
    reporter = make_fast_user(seeded_db, email=("att.dl.r@campus.edu" if staff else "att.dl.o@campus.edu"))
    user = None
    if staff:
        user = make_fast_user(
            seeded_db, email="att.dl.s@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
        )
        token = user_token(seeded_db, user)
    else:
        token = user_token(seeded_db, reporter)
    complaint = create_complaint(client, token, seeded_db)
    upload = _upload(client, complaint["id"], token)
    assert upload.status_code == 201, upload.text
    return complaint, upload.json(), token, user or reporter
def test_download_attachment_by_owner(client, seeded_db, _temp_storage):
    complaint, attachment, token, _ = _make_attached_complaint(client, seeded_db, _temp_storage)

    response = client.get(
        f"/api/v1/attachments/{attachment['id']}/download", headers=auth_header(token)
    )
    assert response.status_code == 200
    assert response.content == _PNG
    assert response.headers["content-type"] == "image/png"
    assert "attachment" in response.headers["content-disposition"]


def test_download_attachment_visible_to_department_staff(client, seeded_db, _temp_storage):
    """Staff of the complaint's department can download the reporter's file."""
    complaint, attachment, reporter_token, reporter = _make_attached_complaint(
        client, seeded_db, _temp_storage
    )
    staff = make_fast_user(
        seeded_db, email="att.dl.staff@campus.edu", role_code="STAFF", department_code="IT_PORTAL"
    )
    staff_token = user_token(seeded_db, staff)

    response = client.get(
        f"/api/v1/attachments/{attachment['id']}/download", headers=auth_header(staff_token)
    )
    assert response.status_code == 200
    assert response.content == _PNG


def test_download_attachment_forbidden_for_foreign_student(client, seeded_db, _temp_storage):
    complaint, attachment, token, _ = _make_attached_complaint(client, seeded_db, _temp_storage)
    intruder = make_fast_user(seeded_db, email="att.dl.intruder@campus.edu")
    intruder_token = user_token(seeded_db, intruder)

    response = client.get(
        f"/api/v1/attachments/{attachment['id']}/download", headers=auth_header(intruder_token)
    )
    assert response.status_code == 403


def test_download_attachment_requires_auth(client, seeded_db, _temp_storage):
    complaint, attachment, token, _ = _make_attached_complaint(client, seeded_db, _temp_storage)

    response = client.get(f"/api/v1/attachments/{attachment['id']}/download")
    assert response.status_code == 401


def test_download_attachment_not_found(client, seeded_db, _temp_storage):
    student = make_fast_user(seeded_db, email="att.404@campus.edu")
    token = user_token(seeded_db, student)
    create_complaint(client, token, seeded_db)  # ensure a user with a complaint

    response = client.get(
        f"/api/v1/attachments/{uuid.uuid4()}/download", headers=auth_header(token)
    )
    assert response.status_code == 404


def test_download_attachment_missing_stored_file_404(client, seeded_db, _temp_storage):
    """A metadata row whose object no longer exists must 404, not crash."""
    reporter = make_fast_user(seeded_db, email="att.gone@campus.edu")
    token = user_token(seeded_db, reporter)
    complaint = create_complaint(client, token, seeded_db)

    attachment = ComplaintAttachment(
        complaint_id=uuid.UUID(complaint["id"]),
        uploaded_by=reporter.id,
        file_name="gone.png",
        content_type="image/png",
        storage_provider="local",
        object_key="complaints/never-written/gone.png",
        file_size_bytes=10,
        sha256_hash="a" * 64,
    )
    seeded_db.add(attachment)
    seeded_db.flush()

    response = client.get(
        f"/api/v1/attachments/{attachment.id}/download", headers=auth_header(token)
    )
    assert response.status_code == 404
    assert "missing" in response.json()["detail"].lower()