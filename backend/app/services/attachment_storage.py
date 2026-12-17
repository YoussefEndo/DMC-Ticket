from __future__ import annotations

import logging
import os
import unicodedata
import uuid
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from PIL import Image

from app.core.config import (
    SUPPORTED_IMAGE_MIME_TYPES,
    Settings,
)

logger = logging.getLogger(__name__)

CHUNK_SIZE = 64 * 1024
MAX_IMAGE_DIMENSION = 20_000
MAX_IMAGE_PIXELS = 25_000_000
MAX_FILE_NAME_LENGTH = 255

_EXTENSION_TO_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_MIME_TO_FORMAT = {
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/webp": "WEBP",
}
_MIME_TO_STORED_EXTENSION = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


class AttachmentFileError(Exception):
    """Raised when client-supplied file metadata or content is invalid."""


class AttachmentStorageError(Exception):
    """Raised when the storage backend cannot safely complete an operation."""


class AttachmentFileNotFoundError(AttachmentStorageError):
    """Raised when an attachment file is missing from storage."""


@dataclass(frozen=True, slots=True)
class SavedAttachment:
    file_name: str
    stored_name: str
    relative_path: str
    mime_type: str
    file_size: int


def sanitize_attachment_filename(value: str | None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AttachmentFileError("Nom de fichier obligatoire.")
    normalized = unicodedata.normalize("NFC", value).replace("\\", "/")
    base_name = normalized.rsplit("/", 1)[-1]
    cleaned = "".join(
        character
        for character in base_name
        if ord(character) >= 32 and ord(character) != 127
    ).strip()
    if cleaned in {"", ".", ".."}:
        raise AttachmentFileError("Nom de fichier invalide.")
    if len(cleaned) > MAX_FILE_NAME_LENGTH:
        raise AttachmentFileError("Nom de fichier trop long.")
    return cleaned


def safe_download_filename(value: str) -> str:
    try:
        return sanitize_attachment_filename(value)
    except AttachmentFileError:
        return "piece-jointe"


def _normalize_declared_mime(value: str | None) -> str:
    if not isinstance(value, str):
        raise AttachmentFileError("Type MIME obligatoire.")
    return value.split(";", 1)[0].strip().lower()


def _magic_bytes_match(expected_mime: str, header: bytes) -> bool:
    if expected_mime == "image/png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if expected_mime == "image/jpeg":
        return header.startswith(b"\xff\xd8\xff")
    if expected_mime == "image/webp":
        return (
            len(header) >= 12
            and header[0:4] == b"RIFF"
            and header[8:12] == b"WEBP"
        )
    return False


class AttachmentStorage:
    """Server-side storage for validated ticket screenshot attachments."""

    def __init__(
        self,
        storage_dir: Path,
        *,
        max_size_bytes: int,
        allowed_mime_types: tuple[str, ...],
    ) -> None:
        self._storage_dir = Path(storage_dir).resolve()
        self._max_size_bytes = max_size_bytes
        self._allowed_mime_types = frozenset(allowed_mime_types)

    @classmethod
    def from_settings(cls, settings: Settings) -> "AttachmentStorage":
        return cls(
            settings.storage_dir,
            max_size_bytes=settings.max_upload_size_bytes,
            allowed_mime_types=settings.allowed_image_mime_types,
        )

    @property
    def storage_dir(self) -> Path:
        return self._storage_dir

    @property
    def max_size_bytes(self) -> int:
        return self._max_size_bytes

    def _ensure_storage_dir(self) -> Path:
        try:
            self._storage_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            if not self._storage_dir.is_dir():
                raise AttachmentStorageError("Répertoire de stockage indisponible.")
        except AttachmentStorageError:
            raise
        except OSError:
            logger.error("Unable to prepare attachment storage directory")
            raise AttachmentStorageError(
                "Répertoire de stockage indisponible."
            ) from None
        return self._storage_dir

    def _resolve_relative_path(self, relative_path: str) -> Path:
        if not isinstance(relative_path, str) or not relative_path or "\x00" in relative_path:
            raise AttachmentStorageError("Chemin de stockage invalide.")
        candidate = (self._storage_dir / relative_path).resolve(strict=False)
        if candidate == self._storage_dir or not candidate.is_relative_to(self._storage_dir):
            raise AttachmentStorageError("Chemin de stockage invalide.")
        return candidate

    def save(
        self,
        stream: BinaryIO,
        *,
        original_filename: str | None,
        declared_content_type: str | None,
    ) -> SavedAttachment:
        file_name = sanitize_attachment_filename(original_filename)
        suffix = Path(file_name).suffix.lower()
        expected_mime = _EXTENSION_TO_MIME.get(suffix)
        if expected_mime is None or expected_mime not in SUPPORTED_IMAGE_MIME_TYPES:
            raise AttachmentFileError(
                "Format de fichier non autorisé. Formats acceptés : PNG, JPEG, WebP."
            )
        if expected_mime not in self._allowed_mime_types:
            raise AttachmentFileError("Format de fichier non autorisé par la configuration.")

        declared_mime = _normalize_declared_mime(declared_content_type)
        if declared_mime not in self._allowed_mime_types:
            raise AttachmentFileError("Type MIME non autorisé.")
        if declared_mime != expected_mime:
            raise AttachmentFileError(
                "Le type MIME déclaré ne correspond pas à l'extension du fichier."
            )

        root = self._ensure_storage_dir()
        stored_name = f"{uuid.uuid4().hex}{_MIME_TO_STORED_EXTENSION[expected_mime]}"
        final_path = root / stored_name
        if final_path.parent.resolve(strict=False) != root:
            raise AttachmentStorageError("Chemin de stockage invalide.")

        try:
            descriptor = os.open(
                final_path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
        except FileExistsError:
            raise AttachmentStorageError("Conflit de nom de stockage.") from None
        except OSError:
            logger.error("Unable to create attachment file in configured storage")
            raise AttachmentStorageError("Enregistrement du fichier impossible.") from None

        total_size = 0
        header = bytearray()
        try:
            try:
                with os.fdopen(descriptor, "wb") as destination:
                    while True:
                        chunk = stream.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        if not isinstance(chunk, (bytes, bytearray)):
                            raise AttachmentStorageError(
                                "Flux de fichier invalide."
                            )
                        total_size += len(chunk)
                        if total_size > self._max_size_bytes:
                            raise AttachmentFileError(
                                "Fichier trop volumineux."
                            )
                        if len(header) < 16:
                            header.extend(chunk[: 16 - len(header)])
                        destination.write(chunk)
            except AttachmentStorageError:
                raise
            except AttachmentFileError:
                raise
            except OSError:
                logger.error("Unable to write attachment file to storage")
                raise AttachmentStorageError(
                    "Enregistrement du fichier impossible."
                ) from None
            except Exception:
                logger.error("Unable to read or write attachment upload stream")
                raise AttachmentStorageError(
                    "Enregistrement du fichier impossible."
                ) from None

            if total_size == 0:
                raise AttachmentFileError("Fichier vide.")
            if not _magic_bytes_match(expected_mime, bytes(header)):
                raise AttachmentFileError(
                    "Contenu du fichier incompatible avec le format déclaré."
                )
            self._validate_image(final_path, expected_mime)
        except Exception:
            self._unlink_created_file(final_path)
            raise

        return SavedAttachment(
            file_name=file_name,
            stored_name=stored_name,
            relative_path=stored_name,
            mime_type=expected_mime,
            file_size=total_size,
        )

    @staticmethod
    def _validate_image(path: Path, expected_mime: str) -> None:
        expected_format = _MIME_TO_FORMAT[expected_mime]
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as image:
                    if image.format != expected_format:
                        raise AttachmentFileError(
                            "Le contenu réel de l'image ne correspond pas au format déclaré."
                        )
                    width, height = image.size
                    if (
                        width <= 0
                        or height <= 0
                        or width > MAX_IMAGE_DIMENSION
                        or height > MAX_IMAGE_DIMENSION
                        or width * height > MAX_IMAGE_PIXELS
                    ):
                        raise AttachmentFileError("Dimensions d'image invalides.")
                    image.verify()
                with Image.open(path) as image:
                    if image.format != expected_format:
                        raise AttachmentFileError("Format d'image invalide.")
                    image.load()
        except AttachmentFileError:
            raise
        except Exception:
            # Any decoder failure on untrusted client content fails closed.
            raise AttachmentFileError("Image invalide ou corrompue.") from None

    def resolve_existing(self, relative_path: str) -> Path:
        candidate = self._resolve_relative_path(relative_path)
        try:
            if not candidate.exists() or not candidate.is_file():
                raise AttachmentFileNotFoundError()
        except OSError:
            raise AttachmentFileNotFoundError() from None
        return candidate

    def delete_file(self, relative_path: str) -> bool:
        try:
            candidate = self._resolve_relative_path(relative_path)
            if candidate.exists() and candidate.is_file():
                candidate.unlink()
            return True
        except AttachmentStorageError:
            logger.error("Refused unsafe attachment file cleanup path")
            return False
        except OSError:
            logger.error("Unable to remove attachment file from storage")
            return False

    @staticmethod
    def _unlink_created_file(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.error("Unable to clean up a newly created attachment file")
