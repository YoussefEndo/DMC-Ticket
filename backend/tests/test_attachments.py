import json
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_ticket_service
from app.core.config import SUPPORTED_IMAGE_MIME_TYPES
from app.core.security import CSRF_HEADER_NAME
from app.main import app
from app.models import (
    Attachment,
    Comment,
    Role,
    Ticket,
    TicketHistory,
    TicketStatus,
    TicketValidation,
    ValidationStatus,
)
from app.repositories.ticket_repository import TicketRepository
from app.services.attachment_storage import AttachmentStorage
from app.services.ticket_service import TicketService
from tests.attachment_helpers import image_bytes, upload_attachment
from tests.auth_helpers import (
    LOCAL_PASSWORD,
    login,
    logout,
    make_local_user,
)
from tests.factories import (
    make_attachment,
    make_category,
    make_ticket,
)
from tests.ticket_helpers import csrf_headers, login_user


def _history_entries(db_session: Session, ticket_id: UUID) -> list[TicketHistory]:
    db_session.expire_all()
    return list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == ticket_id)
            .order_by(TicketHistory.created_at.asc(), TicketHistory.id.asc())
        ).scalars()
    )


def _assert_no_path_leak(text: str, storage_dir: object = None) -> None:
    assert "file_path" not in text
    assert "stored_name" not in text
    assert "password_hash" not in text
    assert "test-password-hash" not in text
    assert "/storage/uploads" not in text
    if storage_dir is not None:
        assert str(storage_dir) not in text


def test_requester_uploads_valid_screenshot_lists_details_and_downloads_safely(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    content = image_bytes("PNG")
    sentinel = attachment_storage.storage_dir.parent / "sentinel.txt"
    sentinel.write_text("keep", encoding="utf-8")

    response = upload_attachment(
        api_client,
        ticket.id,
        content,
        filename="../dossier/Capture écran.PNG",
        content_type="image/png",
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["ticket_id"] == str(ticket.id)
    assert payload["file_name"] == "Capture écran.PNG"
    assert payload["mime_type"] == "image/png"
    assert payload["file_size"] == len(content)
    assert payload["attachment_type"] == "SCREENSHOT"
    assert payload["uploader"]["id"] == str(requester.id)
    assert payload["created_at"].endswith("Z") or "+00:00" in payload["created_at"]
    assert payload["validation"] is None
    _assert_no_path_leak(response.text, attachment_storage.storage_dir)
    attachment_id = UUID(payload["id"])

    db_session.expire_all()
    attachment = db_session.get(Attachment, attachment_id)
    assert attachment is not None
    assert re.fullmatch(r"[0-9a-f]{32}\.png", attachment.stored_name)
    assert attachment.stored_name != attachment.file_name
    assert attachment.file_path == attachment.stored_name
    stored_path = attachment_storage.storage_dir / attachment.stored_name
    assert stored_path.is_file()
    assert stored_path.read_bytes() == content
    assert stat.S_IMODE(stored_path.stat().st_mode) == 0o600
    assert sorted(path.name for path in attachment_storage.storage_dir.iterdir()) == [
        attachment.stored_name
    ]
    assert sentinel.read_text(encoding="utf-8") == "keep"

    entries = _history_entries(db_session, ticket.id)
    assert len(entries) == 1
    upload_entry = entries[0]
    assert upload_entry.action == "ATTACHMENT_UPLOADED"
    assert upload_entry.user_id == requester.id
    assert upload_entry.old_value is None
    assert upload_entry.created_at.tzinfo is not None
    metadata = json.loads(upload_entry.new_value)
    assert metadata == {
        "attachment_id": str(attachment.id),
        "attachment_type": "SCREENSHOT",
        "file_name": "Capture écran.PNG",
        "file_size": len(content),
        "mime_type": "image/png",
    }
    assert attachment.stored_name not in upload_entry.new_value

    listing = api_client.get(f"/api/v1/tickets/{ticket.id}/attachments")
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == str(attachment.id)
    assert listing.json()["items"][0]["validation"] is None
    _assert_no_path_leak(listing.text, attachment_storage.storage_dir)

    detail = api_client.get(
        f"/api/v1/tickets/{ticket.id}/attachments/{attachment.id}"
    )
    assert detail.status_code == 200, detail.text
    assert detail.json() == payload
    _assert_no_path_leak(detail.text, attachment_storage.storage_dir)

    ticket_detail = api_client.get(f"/api/v1/tickets/{ticket.id}")
    assert ticket_detail.status_code == 200, ticket_detail.text
    assert ticket_detail.json()["attachments"][0]["id"] == str(attachment.id)
    _assert_no_path_leak(ticket_detail.text, attachment_storage.storage_dir)

    download = api_client.get(
        f"/api/v1/tickets/{ticket.id}/attachments/{attachment.id}/download"
    )
    assert download.status_code == 200
    assert download.content == content
    assert download.headers["content-type"].startswith("image/png")
    disposition = download.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert "Capture" in disposition
    assert download.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in download.headers["content-security-policy"]
    assert "no-store" in download.headers["cache-control"]
    _assert_no_path_leak(download.text, attachment_storage.storage_dir)
    _assert_no_path_leak(str(download.headers), attachment_storage.storage_dir)


@pytest.mark.parametrize(
    ("fmt", "filename", "mime", "extension"),
    [
        ("JPEG", "capture.jpg", "image/jpeg", "jpg"),
        ("WEBP", "capture.webp", "image/webp", "webp"),
    ],
)
def test_upload_accepts_jpeg_and_webp_with_canonical_metadata(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
    fmt: str,
    filename: str,
    mime: str,
    extension: str,
) -> None:
    category = make_category(db_session)
    requester = login_user(db_session, api_client, username="demandeur")
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    content = image_bytes(fmt)

    response = upload_attachment(
        api_client,
        ticket.id,
        content,
        filename=filename,
        content_type=mime,
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["mime_type"] == mime
    assert payload["file_name"] == filename
    assert payload["file_size"] == len(content)
    db_session.expire_all()
    attachment = db_session.get(Attachment, UUID(payload["id"]))
    assert attachment is not None
    assert re.fullmatch(rf"[0-9a-f]{{32}}\.{extension}", attachment.stored_name)
    assert (attachment_storage.storage_dir / attachment.stored_name).read_bytes() == content


def test_requester_upload_rejects_spoofed_empty_malformed_oversized_and_bad_metadata(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    requester = login_user(db_session, api_client, username="demandeur")
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    png = image_bytes("PNG")
    jpeg = image_bytes("JPEG")

    invalid_files = [
        ("capture.txt", png, "image/png"),
        ("capture.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"),
        ("capture.html", b"<html><script>alert(1)</script></html>", "image/png"),
        ("capture.png", b"<html><script>alert(1)</script></html>", "image/png"),
        ("capture.png", b"PK\x03\x04archive", "image/png"),
        ("capture.zip", b"PK\x03\x04archive", "application/zip"),
        ("capture.pdf", b"%PDF-1.7\n%fake", "application/pdf"),
        ("capture.png", png, "text/plain"),
        ("capture.png", png, "image/jpeg"),
        ("capture.jpg", png, "image/jpeg"),
        ("capture.png", jpeg, "image/png"),
        ("capture.webp", png, "image/webp"),
        ("capture.png", b"", "image/png"),
        ("capture.png", b"\x89PNG\r\n\x1a\n", "image/png"),
        ("capture.png", b"\x89PNG\r\n\x1a\nnot-a-real-png", "image/png"),
        ("a" * 252 + ".png", png, "image/png"),
        ("..", png, "image/png"),
        (".", png, "image/png"),
    ]
    for filename, content, mime in invalid_files:
        response = upload_attachment(
            api_client,
            ticket.id,
            content,
            filename=filename,
            content_type=mime,
        )
        assert response.status_code == 422, (filename, response.text)
        detail = response.json()["detail"]
        assert isinstance(detail, str)
        assert str(attachment_storage.storage_dir) not in response.text
        assert "Traceback" not in response.text

    assert (
        db_session.execute(
            select(func.count()).select_from(Attachment).where(Attachment.ticket_id == ticket.id)
        ).scalar_one()
        == 0
    )
    assert _history_entries(db_session, ticket.id) == []
    if attachment_storage.storage_dir.exists():
        assert list(attachment_storage.storage_dir.iterdir()) == []

    baseline = upload_attachment(
        api_client,
        ticket.id,
        png,
        filename="capture.png",
        content_type="image/png",
    )
    assert baseline.status_code == 201, baseline.text
    baseline_id = UUID(baseline.json()["id"])
    baseline_path = (
        attachment_storage.storage_dir / db_session.get(Attachment, baseline_id).stored_name
    )
    baseline_bytes = baseline_path.read_bytes()

    rejected_after_baseline = upload_attachment(
        api_client,
        ticket.id,
        b"<html><script>alert(1)</script></html>",
        filename="capture.png",
        content_type="image/png",
    )
    assert rejected_after_baseline.status_code == 422
    assert baseline_path.read_bytes() == baseline_bytes
    db_session.expire_all()
    assert list(
        db_session.execute(
            select(Attachment.id).where(Attachment.ticket_id == ticket.id)
        ).scalars()
    ) == [baseline_id]

    small_storage = AttachmentStorage(
        attachment_storage.storage_dir.parent / "small-uploads",
        max_size_bytes=len(png) - 1,
        allowed_mime_types=SUPPORTED_IMAGE_MIME_TYPES,
    )
    previous_override = app.dependency_overrides[get_ticket_service]
    app.dependency_overrides[get_ticket_service] = lambda: TicketService(
        db_session, storage=small_storage
    )
    try:
        oversized = upload_attachment(
            api_client,
            ticket.id,
            png,
            filename="capture.png",
            content_type="image/png",
        )
    finally:
        app.dependency_overrides[get_ticket_service] = previous_override
    assert oversized.status_code == 422
    assert "volumineux" in oversized.json()["detail"]
    if small_storage.storage_dir.exists():
        assert list(small_storage.storage_dir.iterdir()) == []
    assert baseline_path.read_bytes() == baseline_bytes
    assert "file" not in oversized.json()


def test_attachment_endpoints_require_auth_csrf_and_enforce_roles_and_ownership(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    alice = make_local_user(db_session, username="alice", email="alice@dmc.local")
    bob = make_local_user(db_session, username="bob", email="bob@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    alice_ticket = make_ticket(db_session, category=category, requester=alice)
    db_session.flush()
    missing_ticket = uuid4()
    missing_attachment = uuid4()
    png = image_bytes("PNG")

    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/attachments").status_code == 401
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{missing_attachment}"
        ).status_code
        == 401
    )
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{missing_attachment}/download"
        ).status_code
        == 401
    )
    assert (
        api_client.delete(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{missing_attachment}"
        ).status_code
        == 401
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{alice_ticket.id}/attachments",
            files={"file": ("capture.png", png, "image/png")},
        ).status_code
        == 401
    )
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/validations").status_code == 401
    assert (
        api_client.post(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{missing_attachment}/validate",
            json={},
        ).status_code
        == 401
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{missing_attachment}/reject",
            json={"comment": "Motif"},
        ).status_code
        == 401
    )
    assert (
        upload_attachment(
            api_client,
            missing_ticket,
            png,
        ).status_code
        == 401
    )

    assert login(api_client, username="alice", password=LOCAL_PASSWORD).status_code == 200
    upload = upload_attachment(api_client, alice_ticket.id, png)
    assert upload.status_code == 201, upload.text
    attachment_id = upload.json()["id"]
    stored_path = (
        attachment_storage.storage_dir
        / db_session.get(Attachment, UUID(attachment_id)).stored_name
    )

    assert login(api_client, username="bob", password=LOCAL_PASSWORD).status_code == 200
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/attachments").status_code == 404
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}"
        ).status_code
        == 404
    )
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}/download"
        ).status_code
        == 404
    )
    assert (
        api_client.delete(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )
    assert upload_attachment(api_client, alice_ticket.id, png).status_code == 404
    assert stored_path.exists()

    assert login(api_client, username="alice", password=LOCAL_PASSWORD).status_code == 200
    for headers in ({}, csrf_headers(api_client, token="invalid")):
        assert (
            upload_attachment(
                api_client,
                alice_ticket.id,
                png,
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            api_client.delete(
                f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}",
                headers=headers,
            ).status_code
            == 403
        )
    assert stored_path.exists()
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/validations").status_code == 403
    for decision in ("validate", "reject"):
        response = api_client.post(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}/{decision}",
            json={"comment": "Tentative"},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 403
    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(Attachment)).scalar_one() == 1
    assert (
        db_session.execute(select(func.count()).select_from(TicketValidation)).scalar_one()
        == 0
    )

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    admin_upload = upload_attachment(api_client, alice_ticket.id, png, filename="admin.png")
    assert admin_upload.status_code == 201, admin_upload.text
    admin_attachment_id = admin_upload.json()["id"]
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/attachments").status_code == 200
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{admin_attachment_id}/download"
        ).status_code
        == 200
    )
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/validations").status_code == 200
    for decision in ("validate", "reject"):
        response = api_client.post(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{admin_attachment_id}/{decision}",
            json={"comment": "Motif"},
        )
        assert response.status_code == 403
    validated = api_client.post(
        f"/api/v1/tickets/{alice_ticket.id}/attachments/{admin_attachment_id}/validate",
        json={},
        headers=csrf_headers(api_client),
    )
    assert validated.status_code == 201, validated.text
    assert validated.json()["validator"]["id"] == str(admin.id)

    assert logout(api_client).status_code == 204
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/attachments").status_code == 401
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}"
        ).status_code
        == 401
    )
    assert (
        api_client.get(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}/download"
        ).status_code
        == 401
    )
    assert api_client.get(f"/api/v1/tickets/{alice_ticket.id}/validations").status_code == 401
    assert (
        upload_attachment(api_client, alice_ticket.id, png).status_code == 401
    )
    assert (
        api_client.delete(
            f"/api/v1/tickets/{alice_ticket.id}/attachments/{attachment_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 401
    )


def test_attachment_cross_ticket_association_missing_and_unsafe_storage_paths(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    alice = make_local_user(db_session, username="alice", email="alice@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    ticket_a = make_ticket(db_session, category=category, requester=alice, title="A")
    ticket_b = make_ticket(db_session, category=category, requester=alice, title="B")
    db_session.flush()
    assert login(api_client, username="alice", password=LOCAL_PASSWORD).status_code == 200
    uploaded = upload_attachment(api_client, ticket_a.id, image_bytes("PNG"))
    assert uploaded.status_code == 201
    attachment_id = uploaded.json()["id"]
    db_session.expire_all()
    attachment = db_session.get(Attachment, UUID(attachment_id))
    stored_path = attachment_storage.storage_dir / attachment.stored_name

    for path in (
        f"/api/v1/tickets/{ticket_b.id}/attachments/{attachment_id}",
        f"/api/v1/tickets/{ticket_b.id}/attachments/{attachment_id}/download",
    ):
        response = api_client.get(path)
        assert response.status_code == 404, (path, response.text)
    assert stored_path.exists()

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    for method in ("get", "post"):
        path = f"/api/v1/tickets/{ticket_b.id}/attachments/{attachment_id}"
        if method == "get":
            response = api_client.get(path)
        else:
            response = api_client.post(
                f"{path}/validate", json={}, headers=csrf_headers(api_client)
            )
        assert response.status_code == 404
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket_b.id}/attachments/{attachment_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )
    assert stored_path.exists()

    stored_path.unlink()
    missing = api_client.get(
        f"/api/v1/tickets/{ticket_a.id}/attachments/{attachment_id}/download"
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Pièce jointe introuvable."
    assert "file_path" not in missing.text
    assert str(attachment_storage.storage_dir) not in missing.text

    outside = attachment_storage.storage_dir.parent / "outside.txt"
    outside.write_text("do not delete", encoding="utf-8")
    unsafe = make_attachment(
        db_session,
        ticket=ticket_a,
        uploader=alice,
        file_name="unsafe.png",
        stored_name="unsafe-record.png",
        file_path="../../outside.txt",
    )
    db_session.flush()
    unsafe_download = api_client.get(
        f"/api/v1/tickets/{ticket_a.id}/attachments/{unsafe.id}/download"
    )
    assert unsafe_download.status_code == 404
    assert "file_path" not in unsafe_download.text
    assert str(attachment_storage.storage_dir) not in unsafe_download.text
    deleted = api_client.delete(
        f"/api/v1/tickets/{ticket_a.id}/attachments/{unsafe.id}",
        headers=csrf_headers(api_client),
    )
    assert deleted.status_code == 204, deleted.text
    assert outside.read_text(encoding="utf-8") == "do not delete"
    db_session.expire_all()
    assert db_session.get(Attachment, unsafe.id) is None


def test_attachment_deletion_rules_audit_and_immutability(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    png = image_bytes("PNG")

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    first = upload_attachment(api_client, ticket.id, png, filename="one.png")
    assert first.status_code == 201
    first_id = UUID(first.json()["id"])
    db_session.expire_all()
    first_record = db_session.get(Attachment, first_id)
    first_path = attachment_storage.storage_dir / first_record.stored_name
    assert first_path.exists()

    deleted = api_client.delete(
        f"/api/v1/tickets/{ticket.id}/attachments/{first_id}",
        headers=csrf_headers(api_client),
    )
    assert deleted.status_code == 204
    assert not first_path.exists()
    db_session.expire_all()
    assert db_session.get(Attachment, first_id) is None
    entries = _history_entries(db_session, ticket.id)
    assert [entry.action for entry in entries] == [
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_DELETED",
    ]
    deletion_metadata = json.loads(entries[1].old_value)
    assert deletion_metadata["attachment_id"] == str(first_id)
    assert deletion_metadata["file_name"] == "one.png"
    assert deletion_metadata["mime_type"] == "image/png"
    assert deletion_metadata["file_size"] == len(png)
    assert deletion_metadata["attachment_type"] == "SCREENSHOT"
    assert "stored_name" not in entries[1].old_value
    assert "file_path" not in entries[1].old_value
    assert entries[1].new_value is None
    assert entries[1].user_id == requester.id
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{first_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )

    second = upload_attachment(api_client, ticket.id, png, filename="two.png")
    assert second.status_code == 201
    second_id = UUID(second.json()["id"])
    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    rejected = api_client.post(
        f"/api/v1/tickets/{ticket.id}/attachments/{second_id}/reject",
        json={"comment": "Capture illisible"},
        headers=csrf_headers(api_client),
    )
    assert rejected.status_code == 201, rejected.text
    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    db_session.expire_all()
    second_path = (
        attachment_storage.storage_dir / db_session.get(Attachment, second_id).stored_name
    )
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{second_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 204
    )
    assert not second_path.exists()
    db_session.expire_all()
    assert db_session.get(Attachment, second_id) is None
    assert (
        db_session.execute(
            select(TicketValidation).where(TicketValidation.attachment_id == second_id)
        ).scalar_one_or_none()
        is None
    )
    entries = _history_entries(db_session, ticket.id)
    assert [entry.action for entry in entries] == [
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_DELETED",
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_REJECTED",
        "ATTACHMENT_DELETED",
    ]
    last_metadata = json.loads(entries[-1].old_value)
    assert last_metadata["previous_validation_status"] == "REJECTED"
    assert last_metadata["previous_validation_comment"] == "Capture illisible"

    third = upload_attachment(api_client, ticket.id, png, filename="three.png")
    assert third.status_code == 201
    third_id = UUID(third.json()["id"])
    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{third_id}/validate",
            json={"comment": "Conforme"},
            headers=csrf_headers(api_client),
        ).status_code
        == 201
    )
    for _ in range(2):
        refused = api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{third_id}",
            headers=csrf_headers(api_client),
        )
        assert refused.status_code == 400
        assert "validée" in refused.json()["detail"]
    db_session.expire_all()
    third_record = db_session.get(Attachment, third_id)
    assert third_record is not None
    assert (attachment_storage.storage_dir / third_record.stored_name).exists()
    assert (
        db_session.execute(
            select(TicketValidation).where(TicketValidation.attachment_id == third_id)
        ).scalar_one().status
        is ValidationStatus.APPROVED
    )
    assert [
        entry.action
        for entry in _history_entries(db_session, ticket.id)
        if entry.action == "ATTACHMENT_DELETED"
    ] == ["ATTACHMENT_DELETED", "ATTACHMENT_DELETED"]

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    fourth = upload_attachment(api_client, ticket.id, png, filename="four.png")
    assert fourth.status_code == 201
    fourth_id = UUID(fourth.json()["id"])
    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/cancel",
            headers=csrf_headers(api_client),
        ).status_code
        == 204
    )
    db_session.expire_all()
    assert db_session.get(Ticket, ticket.id).status is TicketStatus.CLOTURE
    fourth_path = (
        attachment_storage.storage_dir / db_session.get(Attachment, fourth_id).stored_name
    )
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{fourth_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 400
    )
    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{fourth_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 400
    )
    assert fourth_path.exists()
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{uuid4()}",
            headers=csrf_headers(api_client),
        ).status_code
        == 400
    )
    late_upload = upload_attachment(
        api_client,
        ticket.id,
        png,
        filename="late.png",
    )
    assert late_upload.status_code == 400
    assert fourth_path.exists()
    remaining_files = list(attachment_storage.storage_dir.iterdir())
    assert len(remaining_files) == 2
    assert fourth_path in remaining_files


def test_upload_storage_failure_returns_generic_error_without_paths(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
    tmp_path: Path,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    blocked_root = tmp_path / "blocked-storage"
    blocked_root.write_text("not a directory", encoding="utf-8")
    failing_storage = AttachmentStorage(
        blocked_root,
        max_size_bytes=10 * 1024 * 1024,
        allowed_mime_types=SUPPORTED_IMAGE_MIME_TYPES,
    )
    previous_override = app.dependency_overrides[get_ticket_service]
    app.dependency_overrides[get_ticket_service] = lambda: TicketService(
        db_session, storage=failing_storage
    )
    try:
        response = upload_attachment(
            api_client,
            ticket.id,
            image_bytes("PNG"),
            filename="capture.png",
        )
    finally:
        app.dependency_overrides[get_ticket_service] = previous_override

    assert response.status_code == 500
    assert response.json() == {"detail": "Erreur de stockage de la pièce jointe."}
    assert str(blocked_root) not in response.text
    assert str(attachment_storage.storage_dir) not in response.text
    assert "file_path" not in response.text
    assert "Traceback" not in response.text
    assert blocked_root.read_text(encoding="utf-8") == "not a directory"
    db_session.expire_all()
    assert (
        db_session.execute(
            select(func.count()).select_from(Attachment).where(Attachment.ticket_id == ticket.id)
        ).scalar_one()
        == 0
    )
    assert _history_entries(db_session, ticket.id) == []


def test_validation_endpoints_admin_only_rules_history_and_immutability(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    png = image_bytes("PNG")

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    attachments = []
    for index in range(3):
        response = upload_attachment(
            api_client, ticket.id, png, filename=f"capture-{index}.png"
        )
        assert response.status_code == 201
        attachments.append(response.json()["id"])
    first_id, second_id, third_id = attachments

    assert api_client.get(f"/api/v1/tickets/{ticket.id}/validations").status_code == 403
    for decision in ("validate", "reject"):
        response = api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{first_id}/{decision}",
            json={"comment": "Motif"},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 403
    db_session.expire_all()
    assert (
        db_session.execute(select(func.count()).select_from(TicketValidation)).scalar_one()
        == 0
    )

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    listing = api_client.get(f"/api/v1/tickets/{ticket.id}/validations")
    assert listing.status_code == 200
    assert listing.json() == {"items": [], "total": 0}
    assert api_client.get(f"/api/v1/tickets/{uuid4()}/validations").status_code == 404
    assert (
        api_client.post(
            f"/api/v1/tickets/{uuid4()}/attachments/{first_id}/validate",
            json={},
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{uuid4()}/validate",
            json={},
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )

    approved = api_client.post(
        f"/api/v1/tickets/{ticket.id}/attachments/{first_id}/validate",
        json={},
        headers=csrf_headers(api_client),
    )
    assert approved.status_code == 201, approved.text
    approved_payload = approved.json()
    assert approved_payload["ticket_id"] == str(ticket.id)
    assert approved_payload["attachment_id"] == first_id
    assert approved_payload["status"] == "APPROVED"
    assert approved_payload["comment"] is None
    assert approved_payload["validator"]["id"] == str(admin.id)
    assert approved_payload["validated_at"] is not None
    assert "password_hash" not in approved.text
    assert "file_path" not in approved.text
    assert str(attachment_storage.storage_dir) not in approved.text
    assert datetime.fromisoformat(approved_payload["validated_at"]).tzinfo is not None

    for decision, body in (("validate", {}), ("reject", {"comment": "Changement"})):
        repeated = api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{first_id}/{decision}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert repeated.status_code == 400
    assert (
        db_session.get(TicketValidation, UUID(approved_payload["id"])).status
        is ValidationStatus.APPROVED
    )

    invalid_rejections = [
        None,
        {},
        {"comment": "   "},
        {"comment": "x" * 2_001},
        {"comment": "Motif", "validated_by": str(admin.id)},
        {"comment": "Motif", "status": "APPROVED"},
    ]
    for body in invalid_rejections:
        kwargs = {"headers": csrf_headers(api_client)}
        if body is not None:
            kwargs["json"] = body
        response = api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{second_id}/reject",
            **kwargs,
        )
        assert response.status_code == 422, (body, response.text)
    rejected = api_client.post(
        f"/api/v1/tickets/{ticket.id}/attachments/{second_id}/reject",
        json={"comment": "  Capture floue  "},
        headers=csrf_headers(api_client),
    )
    assert rejected.status_code == 201, rejected.text
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["comment"] == "Capture floue"
    assert rejected.json()["validator"]["id"] == str(admin.id)
    assert datetime.fromisoformat(rejected.json()["validated_at"]).tzinfo is not None
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{second_id}/validate",
            json={},
            headers=csrf_headers(api_client),
        ).status_code
        == 400
    )

    third = api_client.post(
        f"/api/v1/tickets/{ticket.id}/attachments/{third_id}/validate",
        json={"comment": "  Conforme  "},
        headers=csrf_headers(api_client),
    )
    assert third.status_code == 201, third.text
    assert third.json()["comment"] == "Conforme"

    listing = api_client.get(f"/api/v1/tickets/{ticket.id}/validations")
    assert listing.status_code == 200
    assert listing.json()["total"] == 3
    assert {item["attachment_id"] for item in listing.json()["items"]} == {
        first_id,
        second_id,
        third_id,
    }
    entries = _history_entries(db_session, ticket.id)
    assert [entry.action for entry in entries] == [
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_VALIDATED",
        "ATTACHMENT_REJECTED",
        "ATTACHMENT_VALIDATED",
    ]
    rejected_metadata = json.loads(entries[4].new_value)
    assert rejected_metadata["attachment_id"] == second_id
    assert rejected_metadata["status"] == "REJECTED"
    assert rejected_metadata["comment"] == "Capture floue"
    assert "stored_name" not in entries[4].new_value
    assert "file_path" not in entries[4].new_value
    assert all(entry.user_id == admin.id for entry in entries[3:])

    closed = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Clôturé",
        status=TicketStatus.CLOTURE,
    )
    db_session.flush()
    closed_attachment = make_attachment(
        db_session,
        ticket=closed,
        uploader=requester,
        file_name="closed.png",
        stored_name="closed.png",
    )
    db_session.flush()
    for decision, body in (("validate", {}), ("reject", {"comment": "Trop tard"})):
        response = api_client.post(
            f"/api/v1/tickets/{closed.id}/attachments/{closed_attachment.id}/{decision}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 400, response.text

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.get(
            f"/api/v1/tickets/{ticket.id}/attachments/{second_id}"
        ).json()["file_name"]
        == "capture-1.png"
    )
    detail = api_client.get(f"/api/v1/tickets/{ticket.id}/attachments/{second_id}")
    detail_payload = detail.json()
    assert detail_payload["validation"] == {
        "status": "REJECTED",
        "comment": "Capture floue",
        "validated_at": detail_payload["validation"]["validated_at"],
    }
    assert detail_payload["validation"]["validated_at"] is not None
    # Safe summary only: no validator identity/internal admin-only payload.
    assert "validator" not in detail_payload["validation"]


def test_ticket_closure_requires_all_screenshots_approved_and_records_atomic_audit(
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    db_session.flush()
    png = image_bytes("PNG")

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    for body, expected_status in (({"status": "CLOTURE"}, 422), ({"status": "EN_COURS"}, 400)):
        response = api_client.patch(
            f"/api/v1/tickets/{ticket.id}/status",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == expected_status, response.text
    db_session.expire_all()
    assert db_session.get(Ticket, ticket.id).status is TicketStatus.EN_ATTENTE_VALIDATION
    assert _history_entries(db_session, ticket.id) == []

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    pending_upload = upload_attachment(api_client, ticket.id, png, filename="pending.png")
    assert pending_upload.status_code == 201
    pending_id = pending_upload.json()["id"]
    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    pending_close = api_client.patch(
        f"/api/v1/tickets/{ticket.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert pending_close.status_code == 422
    assert "examinées" in pending_close.json()["detail"].lower()

    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{pending_id}/reject",
            json={"comment": "Capture illisible"},
            headers=csrf_headers(api_client),
        ).status_code
        == 201
    )
    rejected_close = api_client.patch(
        f"/api/v1/tickets/{ticket.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert rejected_close.status_code == 422
    assert "approuvée" in rejected_close.json()["detail"].lower()

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{pending_id}",
            headers=csrf_headers(api_client),
        ).status_code
        == 204
    )
    replacement = upload_attachment(api_client, ticket.id, png, filename="replacement.png")
    assert replacement.status_code == 201
    replacement_id = replacement.json()["id"]
    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{replacement_id}/validate",
            json={"comment": "Conforme"},
            headers=csrf_headers(api_client),
        ).status_code
        == 201
    )
    closed = api_client.patch(
        f"/api/v1/tickets/{ticket.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "CLOTURE"
    assert "password_hash" not in closed.text
    assert "file_path" not in closed.text
    assert str(attachment_storage.storage_dir) not in closed.text

    db_session.expire_all()
    assert db_session.get(Ticket, ticket.id).status is TicketStatus.CLOTURE
    entries = _history_entries(db_session, ticket.id)
    assert [entry.action for entry in entries] == [
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_REJECTED",
        "ATTACHMENT_DELETED",
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_VALIDATED",
        "STATUS_CHANGED",
        "TICKET_CLOSED",
    ]
    status_entry, closed_entry = entries[-2:]
    assert (status_entry.old_value, status_entry.new_value) == (
        "EN_ATTENTE_VALIDATION",
        "CLOTURE",
    )
    assert closed_entry.old_value is None
    closed_metadata = json.loads(closed_entry.new_value)
    assert closed_metadata == {
        "approved_attachment_ids": [replacement_id],
        "approved_screenshot_count": 1,
        "status": "CLOTURE",
    }
    assert closed_entry.user_id == admin.id
    assert closed_entry.created_at.tzinfo is not None
    assert closed_entry.created_at > status_entry.created_at
    assert "stored_name" not in closed_entry.new_value
    assert "file_path" not in closed_entry.new_value

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    denied = api_client.patch(
        f"/api/v1/tickets/{ticket.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert denied.status_code == 403
    assert api_client.post(
        f"/api/v1/tickets/{ticket.id}/attachments/{replacement_id}/validate",
        json={},
        headers=csrf_headers(api_client),
    ).status_code == 403


def test_closure_requires_every_screenshot_approved_and_screenshot_type_evidence(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    document_ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Document seulement",
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    db_session.flush()
    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    png = image_bytes("PNG")
    first = upload_attachment(api_client, ticket.id, png, filename="first.png")
    second = upload_attachment(api_client, ticket.id, png, filename="second.png")
    assert first.status_code == 201 and second.status_code == 201
    first_id, second_id = first.json()["id"], second.json()["id"]

    non_screenshot = make_attachment(
        db_session,
        ticket=document_ticket,
        uploader=requester,
        file_name="document.png",
        stored_name="document.png",
        attachment_type="DOCUMENT",
    )
    db_session.flush()
    db_session.add(
        TicketValidation(
            ticket_id=document_ticket.id,
            attachment_id=non_screenshot.id,
            validated_by=admin.id,
            status=ValidationStatus.APPROVED,
            validated_at=datetime.now(UTC),
        )
    )
    db_session.flush()

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    assert (
        api_client.patch(
            f"/api/v1/tickets/{document_ticket.id}/status",
            json={"status": "CLOTURE"},
            headers=csrf_headers(api_client),
        ).status_code
        == 422
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{first_id}/validate",
            json={},
            headers=csrf_headers(api_client),
        ).status_code
        == 201
    )
    still_pending = api_client.patch(
        f"/api/v1/tickets/{ticket.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert still_pending.status_code == 422
    assert (
        api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{second_id}/validate",
            json={},
            headers=csrf_headers(api_client),
        ).status_code
        == 201
    )
    closed = api_client.patch(
        f"/api/v1/tickets/{ticket.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert closed.status_code == 200, closed.text
    entries = _history_entries(db_session, ticket.id)
    closed_metadata = json.loads(entries[-1].new_value)
    assert set(closed_metadata["approved_attachment_ids"]) == {first_id, second_id}
    assert closed_metadata["approved_screenshot_count"] == 2


def test_attachment_and_workflow_transactions_roll_back_atomically(
    monkeypatch: pytest.MonkeyPatch,
    api_client: TestClient,
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(db_session, username="demandeur", email="d@dmc.local")
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    db_session.commit()
    png = image_bytes("PNG")

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200

    def fail_commit() -> None:
        raise IntegrityError("simulated failure", {}, Exception("boom"))

    with monkeypatch.context() as context:
        context.setattr(TicketRepository, "commit", lambda self: fail_commit())
        failed_upload = upload_attachment(api_client, ticket.id, png, filename="failed.png")
        assert failed_upload.status_code == 400
        assert "file_path" not in failed_upload.text
    assert list(attachment_storage.storage_dir.iterdir()) == []
    db_session.expire_all()
    assert (
        db_session.execute(
            select(func.count()).select_from(Attachment).where(Attachment.ticket_id == ticket.id)
        ).scalar_one()
        == 0
    )
    assert _history_entries(db_session, ticket.id) == []

    uploaded = upload_attachment(api_client, ticket.id, png, filename="valid.png")
    assert uploaded.status_code == 201, uploaded.text
    attachment_id = uploaded.json()["id"]
    db_session.expire_all()
    attachment = db_session.get(Attachment, UUID(attachment_id))
    file_path = attachment_storage.storage_dir / attachment.stored_name
    original_bytes = file_path.read_bytes()

    with monkeypatch.context() as context:
        context.setattr(TicketRepository, "commit", lambda self: fail_commit())
        failed_delete = api_client.delete(
            f"/api/v1/tickets/{ticket.id}/attachments/{attachment_id}",
            headers=csrf_headers(api_client),
        )
        assert failed_delete.status_code == 400
    db_session.expire_all()
    assert db_session.get(Attachment, UUID(attachment_id)) is not None
    assert file_path.read_bytes() == original_bytes
    assert [entry.action for entry in _history_entries(db_session, ticket.id)] == [
        "ATTACHMENT_UPLOADED"
    ]

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    with monkeypatch.context() as context:
        context.setattr(TicketRepository, "commit", lambda self: fail_commit())
        failed_validation = api_client.post(
            f"/api/v1/tickets/{ticket.id}/attachments/{attachment_id}/validate",
            json={"comment": "Conforme"},
            headers=csrf_headers(api_client),
        )
        assert failed_validation.status_code == 400
    db_session.expire_all()
    assert (
        db_session.execute(
            select(TicketValidation).where(TicketValidation.attachment_id == UUID(attachment_id))
        ).scalar_one_or_none()
        is None
    )
    assert [entry.action for entry in _history_entries(db_session, ticket.id)] == [
        "ATTACHMENT_UPLOADED"
    ]

    attente = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Clôture atomique",
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    db_session.flush()
    approved = make_attachment(
        db_session,
        ticket=attente,
        uploader=requester,
        file_name="approved.png",
        stored_name="approved.png",
    )
    db_session.flush()
    db_session.add(
        TicketValidation(
            ticket_id=attente.id,
            attachment_id=approved.id,
            validated_by=admin.id,
            status=ValidationStatus.APPROVED,
            validated_at=datetime.now(UTC),
        )
    )
    db_session.flush()
    db_session.commit()
    with monkeypatch.context() as context:
        context.setattr(TicketRepository, "commit", lambda self: fail_commit())
        failed_close = api_client.patch(
            f"/api/v1/tickets/{attente.id}/status",
            json={"status": "CLOTURE"},
            headers=csrf_headers(api_client),
        )
        assert failed_close.status_code == 400
    db_session.expire_all()
    assert db_session.get(Ticket, attente.id).status is TicketStatus.EN_ATTENTE_VALIDATION
    assert _history_entries(db_session, attente.id) == []
