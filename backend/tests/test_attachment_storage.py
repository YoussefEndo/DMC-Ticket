import logging
import re
import stat
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, SUPPORTED_IMAGE_MIME_TYPES, Settings
from app.models import (
    Attachment,
    Role,
    Ticket,
    TicketHistory,
    TicketStatus,
    TicketValidation,
    ValidationStatus,
)
from app.repositories.ticket_repository import TicketRepository
from app.services import attachment_storage as attachment_storage_module
from app.services.attachment_storage import (
    AttachmentFileError,
    AttachmentStorage,
    AttachmentStorageError,
    sanitize_attachment_filename,
    safe_download_filename,
)
from app.services.ticket_service import (
    TicketNotFoundError,
    TicketService,
    TicketValidationError,
    TicketUnprocessableError,
)
from tests.attachment_helpers import image_bytes
from tests.factories import (
    make_attachment,
    make_category,
    make_ticket,
    make_user,
)


def make_storage(
    path: Path,
    *,
    max_size_bytes: int = 1024 * 1024,
) -> AttachmentStorage:
    return AttachmentStorage(
        path,
        max_size_bytes=max_size_bytes,
        allowed_mime_types=SUPPORTED_IMAGE_MIME_TYPES,
    )


def test_storage_saves_valid_images_with_unpredictable_names_and_safe_permissions(
    tmp_path: Path,
) -> None:
    storage = make_storage(tmp_path / "uploads")
    cases = [
        ("PNG", "image/png", "png"),
        ("JPEG", "image/jpeg", "jpg"),
        ("WEBP", "image/webp", "webp"),
    ]
    stored_names: set[str] = set()
    for fmt, mime, extension in cases:
        content = image_bytes(fmt)
        saved = storage.save(
            BytesIO(content),
            original_filename=f"../dossier/Capture {fmt}.{extension.upper()}",
            declared_content_type=mime,
        )
        assert saved.file_name == f"Capture {fmt}.{extension.upper()}"
        assert saved.mime_type == mime
        assert saved.file_size == len(content)
        assert saved.relative_path == saved.stored_name
        assert re.fullmatch(rf"[0-9a-f]{{32}}\.{extension}", saved.stored_name)
        assert saved.stored_name not in stored_names
        stored_names.add(saved.stored_name)

        resolved = storage.resolve_existing(saved.relative_path)
        assert resolved.parent == storage.storage_dir
        assert resolved.read_bytes() == content
        assert stat.S_IMODE(resolved.stat().st_mode) == 0o600

    assert sorted(path.name for path in storage.storage_dir.iterdir()) == sorted(
        stored_names
    )


def test_storage_preserves_existing_file_on_storage_name_collision(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    storage = make_storage(tmp_path / "uploads")
    content = image_bytes("PNG")
    first = storage.save(
        BytesIO(content),
        original_filename="capture.png",
        declared_content_type="image/png",
    )
    first_path = storage.resolve_existing(first.relative_path)
    fixed_uuid = UUID(hex=first.stored_name.removesuffix(".png"))
    monkeypatch.setattr(
        attachment_storage_module,
        "uuid",
        SimpleNamespace(uuid4=lambda: fixed_uuid),
    )

    with pytest.raises(AttachmentStorageError):
        storage.save(
            BytesIO(content),
            original_filename="capture.png",
            declared_content_type="image/png",
        )

    assert first_path.read_bytes() == content
    assert list(storage.storage_dir.iterdir()) == [first_path]


@pytest.mark.parametrize(
    ("filename", "content", "declared_mime"),
    [
        ("capture.gif", b"GIF89a", "image/gif"),
        ("capture.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"),
        ("capture.pdf", b"%PDF-1.7\n%fake", "application/pdf"),
        ("capture.zip", b"PK\x03\x04archive", "application/zip"),
        ("capture.png", image_bytes("JPEG"), "image/png"),
        ("capture.png", image_bytes("PNG"), "image/jpeg"),
        ("capture.png", image_bytes("PNG"), "text/plain"),
        ("capture.png", b"<html><script>alert(1)</script></html>", "image/png"),
        ("capture.png", b"", "image/png"),
        ("capture.png", b"\x89PNG\r\n\x1a\n", "image/png"),
        ("capture.png", b"\x89PNG\r\n\x1a\nnot-a-real-png", "image/png"),
        (
            "capture.webp",
            b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"broken-webp-data",
            "image/webp",
        ),
        ("a" * 252 + ".png", image_bytes("PNG"), "image/png"),
    ],
)
def test_storage_rejects_invalid_files_without_leaving_artifacts(
    tmp_path: Path,
    filename: str,
    content: bytes,
    declared_mime: str,
) -> None:
    storage = make_storage(tmp_path / "uploads")
    with pytest.raises(AttachmentFileError) as exc_info:
        storage.save(
            BytesIO(content),
            original_filename=filename,
            declared_content_type=declared_mime,
        )
    assert str(storage.storage_dir) not in str(exc_info.value)
    if storage.storage_dir.exists():
        assert list(storage.storage_dir.iterdir()) == []


def test_storage_rejects_oversized_files_without_leaving_artifacts(
    tmp_path: Path,
) -> None:
    content = image_bytes("PNG")
    storage = make_storage(tmp_path / "uploads", max_size_bytes=len(content) - 1)
    with pytest.raises(AttachmentFileError, match="volumineux"):
        storage.save(
            BytesIO(content),
            original_filename="capture.png",
            declared_content_type="image/png",
        )
    assert list(storage.storage_dir.iterdir()) == []


def test_storage_rejects_traversal_symlink_and_external_cleanup(
    tmp_path: Path,
) -> None:
    storage = make_storage(tmp_path / "uploads")
    saved = storage.save(
        BytesIO(image_bytes("PNG")),
        original_filename="capture.png",
        declared_content_type="image/png",
    )
    outside = tmp_path / "outside.txt"
    outside.write_text("do not touch", encoding="utf-8")
    symlink = storage.storage_dir / "link.png"
    symlink.symlink_to(outside)

    for unsafe in ("../outside.txt", str(outside), "link.png", "", "sub/../../outside.txt"):
        with pytest.raises(AttachmentStorageError):
            storage.resolve_existing(unsafe)

    assert storage.delete_file("../outside.txt") is False
    assert storage.delete_file("link.png") is False
    assert outside.read_text(encoding="utf-8") == "do not touch"
    symlink.unlink()
    assert storage.delete_file(saved.relative_path) is True
    assert not (storage.storage_dir / saved.relative_path).exists()


def test_filename_sanitization_removes_paths_and_control_characters() -> None:
    assert sanitize_attachment_filename("../../etc/passwd.png") == "passwd.png"
    assert sanitize_attachment_filename("..\\dossier\\capture.png") == "capture.png"
    assert sanitize_attachment_filename("  capture.png  ") == "capture.png"
    assert sanitize_attachment_filename("cap\x00ture\r\n.png") == "capture.png"
    assert safe_download_filename("../..") == "piece-jointe"

    for invalid in (None, "", "   ", ".", "..", "a" * 252 + ".png"):
        with pytest.raises(AttachmentFileError):
            sanitize_attachment_filename(invalid)


def test_settings_validate_storage_location_and_image_limits() -> None:
    base = {
        "database_url": "postgresql+psycopg://user:pass@localhost:5433/db",
        "jwt_secret_key": "x" * 32,
    }
    public_dir = PROJECT_ROOT / "frontend" / "public" / "uploads"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, storage_dir=public_dir, **base)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, storage_dir=PROJECT_ROOT / "frontend", **base)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, allowed_image_types="image/png,image/svg+xml", **base)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_upload_size_mb=0, **base)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_upload_size_mb=101, **base)

    configured = Settings(
        _env_file=None,
        storage_dir=PROJECT_ROOT / "storage" / "uploads",
        allowed_image_types="IMAGE/PNG, image/png",
        max_upload_size_mb=10,
        **base,
    )
    assert configured.storage_dir == (PROJECT_ROOT / "storage" / "uploads").resolve()
    assert configured.allowed_image_mime_types == ("image/png",)
    assert configured.max_upload_size_bytes == 10 * 1024 * 1024


def test_service_upload_failure_does_not_delete_other_valid_files(
    db_session: Session,
    tmp_path: Path,
) -> None:
    storage = make_storage(tmp_path / "uploads")
    service = TicketService(db_session, storage=storage)
    requester = make_user(db_session, username="demandeur", email="d@dmc.local")
    other = make_user(
        db_session,
        username="autre",
        email="autre@dmc.local",
    )
    category = make_category(db_session)
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()

    valid = service.add_attachment(
        requester,
        ticket.id,
        stream=BytesIO(image_bytes("PNG")),
        original_filename="capture.png",
        declared_content_type="image/png",
    )
    saved_path = storage.resolve_existing(valid.file_path)
    original_bytes = saved_path.read_bytes()

    with pytest.raises(TicketUnprocessableError):
        service.add_attachment(
            requester,
            ticket.id,
            stream=BytesIO(b"<html><script>alert(1)</script></html>"),
            original_filename="capture.png",
            declared_content_type="image/png",
        )

    with pytest.raises(TicketNotFoundError):
        service.add_attachment(
            other,
            ticket.id,
            stream=BytesIO(image_bytes("PNG")),
            original_filename="capture.png",
            declared_content_type="image/png",
        )

    assert saved_path.read_bytes() == original_bytes
    attachments = list(
        db_session.execute(
            select(Attachment).where(Attachment.ticket_id == ticket.id)
        ).scalars()
    )
    assert [attachment.id for attachment in attachments] == [valid.id]
    assert (
        db_session.execute(
            select(TicketHistory).where(TicketHistory.ticket_id == ticket.id)
        ).scalars().all()
        != []
    )


def test_service_size_limit_and_closure_evidence_for_locked_graph(
    db_session: Session,
    tmp_path: Path,
) -> None:
    content = image_bytes("PNG")
    small_storage = make_storage(tmp_path / "uploads", max_size_bytes=len(content) - 1)
    service = TicketService(db_session, storage=small_storage)
    requester = make_user(db_session, username="demandeur", email="d@dmc.local")
    admin = make_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    category = make_category(db_session)
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    db_session.flush()

    with pytest.raises(TicketUnprocessableError, match="volumineux"):
        service.add_attachment(
            requester,
            ticket.id,
            stream=BytesIO(content),
            original_filename="capture.png",
            declared_content_type="image/png",
        )

    attachment = make_attachment(
        db_session,
        ticket=ticket,
        uploader=requester,
        file_name="capture.png",
        stored_name="seeded.png",
    )
    db_session.flush()
    with pytest.raises(TicketValidationError, match="examinées") as exc_info:
        service.change_status(admin, ticket.id, TicketStatus.CLOTURE)
    assert exc_info.value.status_code == 422

    db_session.add(
        TicketValidation(
            ticket_id=ticket.id,
            attachment_id=attachment.id,
            validated_by=admin.id,
            status=ValidationStatus.APPROVED,
            validated_at=datetime.now(UTC),
        )
    )
    db_session.flush()
    closed = service.change_status(admin, ticket.id, TicketStatus.CLOTURE)
    assert closed.status is TicketStatus.CLOTURE
    actions = list(
        db_session.execute(
            select(TicketHistory.action)
            .where(TicketHistory.ticket_id == ticket.id)
            .order_by(TicketHistory.created_at.asc())
        ).scalars()
    )
    assert actions == ["STATUS_CHANGED", "TICKET_CLOSED"]


def test_service_cleanup_failure_is_logged_without_storage_paths(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    db_session: Session,
    tmp_path: Path,
) -> None:
    storage = make_storage(tmp_path / "uploads")
    service = TicketService(db_session, storage=storage)
    requester = make_user(db_session, username="demandeur", email="d@dmc.local")
    category = make_category(db_session)
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()

    def fail_commit(self: TicketRepository) -> None:
        raise IntegrityError("simulated failure", {}, Exception("boom"))

    monkeypatch.setattr(TicketRepository, "commit", fail_commit)
    delete_calls: list[str] = []
    monkeypatch.setattr(
        storage,
        "delete_file",
        lambda relative_path: delete_calls.append(relative_path) or False,
    )
    service_logger = logging.getLogger("app.services.ticket_service")
    previous_disabled = service_logger.disabled
    service_logger.disabled = False
    caplog.clear()
    try:
        with caplog.at_level(logging.ERROR, logger="app.services.ticket_service"):
            with pytest.raises(TicketValidationError, match="enregistrer"):
                service.add_attachment(
                    requester,
                    ticket.id,
                    stream=BytesIO(image_bytes("PNG")),
                    original_filename="capture.png",
                    declared_content_type="image/png",
                )
    finally:
        service_logger.disabled = previous_disabled

    assert delete_calls != []
    assert "Attachment file cleanup did not complete successfully" in caplog.text
    assert str(storage.storage_dir) not in caplog.text
    assert len(list(storage.storage_dir.iterdir())) == 1


def test_storage_cleanup_failure_is_logged_without_storage_paths(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    storage = make_storage(tmp_path / "uploads")

    def fail_unlink(self: Path, *args: object, **kwargs: object) -> None:
        raise OSError("simulated unlink failure")

    monkeypatch.setattr(Path, "unlink", fail_unlink)
    storage_logger = logging.getLogger("app.services.attachment_storage")
    previous_disabled = storage_logger.disabled
    storage_logger.disabled = False
    caplog.clear()
    try:
        with caplog.at_level(logging.ERROR, logger="app.services.attachment_storage"):
            with pytest.raises(AttachmentFileError):
                storage.save(
                    BytesIO(b"<html><script>alert(1)</script></html>"),
                    original_filename="capture.png",
                    declared_content_type="image/png",
                )
    finally:
        storage_logger.disabled = previous_disabled

    assert "Unable to clean up a newly created attachment file" in caplog.text
    assert str(storage.storage_dir) not in caplog.text
