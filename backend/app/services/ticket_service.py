from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, BinaryIO
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, settings as app_settings
from app.models.attachment import Attachment
from app.models.category import Category
from app.models.comment import Comment
from app.models.enums import (
    DeclarationCompleteness,
    TicketSource,
    TicketStatus,
    ValidationStatus,
)
from app.models.history import TicketHistory
from app.models.ticket import Ticket
from app.models.user import User
from app.models.validation import TicketValidation
from app.permissions import ticket_permissions
from app.repositories.ticket_repository import TicketRepository
from app.schemas.ticket import (
    VALIDATION_COMMENT_MAX_LENGTH,
    CommentCreate,
    TicketCreate,
    TicketUpdateAdmin,
    TicketUpdateRequester,
)
from app.services.attachment_storage import (
    AttachmentFileError,
    AttachmentFileNotFoundError,
    AttachmentStorage,
    AttachmentStorageError,
)

ACTION_TICKET_CREATED = "TICKET_CREATED"
ACTION_TICKET_UPDATED = "TICKET_UPDATED"
ACTION_ASSIGNMENT_CHANGED = "ASSIGNMENT_CHANGED"
ACTION_STATUS_CHANGED = "STATUS_CHANGED"
ACTION_TICKET_CANCELLED = "TICKET_CANCELLED"
ACTION_TICKET_CLOSED = "TICKET_CLOSED"
ACTION_ATTACHMENT_UPLOADED = "ATTACHMENT_UPLOADED"
ACTION_ATTACHMENT_DELETED = "ATTACHMENT_DELETED"
ACTION_ATTACHMENT_VALIDATED = "ATTACHMENT_VALIDATED"
ACTION_ATTACHMENT_REJECTED = "ATTACHMENT_REJECTED"
ACTION_DECLARATION_UPDATED = "DECLARATION_UPDATED"
ATTACHMENT_TYPE_SCREENSHOT = "SCREENSHOT"

DEFAULT_DMC_CATEGORY_NAME = "Déclaration d'incident DMC"
DEFAULT_DMC_UAP = "UAP1"


def normalize_machine_mold(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip().upper()
    return v or None


def normalize_references(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in values:
        if item is None:
            continue
        v = str(item).strip()
        if not v:
            continue
        key = v.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(v)
    return cleaned or None


def compute_missing_declaration_fields(ticket: Ticket) -> list[str]:
    missing: list[str] = []
    if ticket.incident_start_datetime is None:
        missing.append("incident_start_datetime")
    if not (ticket.machine_id or "").strip():
        missing.append("machine_id")
    if not (ticket.mold_id or "").strip():
        missing.append("mold_id")
    refs = ticket.references_to_declare or []
    if not any(str(r).strip() for r in refs):
        missing.append("references_to_declare")
    if not (ticket.description or "").strip():
        missing.append("description")
    return missing


def compute_declaration_completeness(ticket: Ticket) -> DeclarationCompleteness:
    # Legacy rows with no DMC declaration fields remain COMPLETE for backward compat.
    has_dmc_data = any([
        ticket.incident_start_datetime is not None,
        bool((ticket.machine_id or "").strip()),
        bool((ticket.mold_id or "").strip()),
        bool(ticket.references_to_declare),
    ])
    if not has_dmc_data:
        return DeclarationCompleteness.COMPLETE
    return (
        DeclarationCompleteness.PENDING_INFORMATION
        if compute_missing_declaration_fields(ticket)
        else DeclarationCompleteness.COMPLETE
    )

logger = logging.getLogger(__name__)


class TicketServiceError(Exception):
    status_code = 400
    default_detail = "Opération impossible."

    def __init__(self, detail: str | None = None) -> None:
        self.detail = detail or self.default_detail
        super().__init__(self.detail)


class TicketNotFoundError(TicketServiceError):
    status_code = 404
    default_detail = "Ticket introuvable."


class TicketValidationError(TicketServiceError):
    status_code = 400
    default_detail = "Opération invalide."


class TicketClosureError(TicketValidationError):
    status_code = 422
    default_detail = "Clôture impossible : preuves de validation insuffisantes."


class TicketForbiddenError(TicketServiceError):
    status_code = 403
    default_detail = "Accès refusé."


class TicketUnprocessableError(TicketServiceError):
    status_code = 422
    default_detail = "Données invalides."


class TicketStorageError(TicketServiceError):
    status_code = 500
    default_detail = "Erreur de stockage de la pièce jointe."


def _normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _history_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


class TicketService:
    """Business rules and atomic operations for tickets."""

    def __init__(
        self,
        session: Session,
        storage: AttachmentStorage | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._repository = TicketRepository(session)
        resolved_settings = settings or app_settings
        self._storage = storage or AttachmentStorage.from_settings(resolved_settings)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def list_tickets(
        self,
        actor: User,
        *,
        status: TicketStatus | None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        page: int = 1,
        page_size: int = 20,
        machine_id: str | None = None,
        mold_id: str | None = None,
        reference: str | None = None,
        incident_from: datetime | None = None,
        incident_to: datetime | None = None,
    ) -> tuple[list[Ticket], int]:
        if not (
            ticket_permissions.is_administrator(actor)
            or ticket_permissions.is_requester(actor)
        ):
            raise TicketForbiddenError()

        if created_from is not None:
            created_from = _normalize_utc(created_from)
        if created_to is not None:
            created_to = _normalize_utc(created_to)
        if (
            created_from is not None
            and created_to is not None
            and created_from > created_to
        ):
            raise TicketValidationError("Plage de dates invalide.")

        cleaned_search = search.strip() if search else None
        if cleaned_search == "":
            cleaned_search = None

        requester_id = actor.id if ticket_permissions.is_requester(actor) else None
        return self._repository.list_tickets(
            requester_id=requester_id,
            status=status,
            created_from=created_from,
            created_to=created_to,
            search=cleaned_search,
            sort_by=sort_by,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
            machine_id=machine_id.strip() if machine_id else None,
            mold_id=mold_id.strip() if mold_id else None,
            reference=reference.strip() if reference else None,
            incident_from=incident_from,
            incident_to=incident_to,
        )

    def get_dmc_dashboard_summary(self, actor: User, **filters) -> dict:
        if not (
            ticket_permissions.is_administrator(actor)
            or ticket_permissions.is_requester(actor)
        ):
            raise TicketForbiddenError()
        requester_id = actor.id if ticket_permissions.is_requester(actor) else None
        return self._repository.get_dmc_summary(
            requester_id=requester_id, **filters
        )

    def get_ticket_detail(
        self, actor: User, ticket_id: UUID
    ) -> tuple[Ticket, list[Comment]]:
        ticket = self._get_accessible_ticket(actor, ticket_id, include_details=True)
        comments = self._repository.list_comments(
            ticket.id,
            include_internal=ticket_permissions.can_view_internal_comments(actor),
        )
        return ticket, comments

    def list_comments(self, actor: User, ticket_id: UUID) -> list[Comment]:
        ticket = self._get_accessible_ticket(actor, ticket_id)
        return self._repository.list_comments(
            ticket.id,
            include_internal=ticket_permissions.can_view_internal_comments(actor),
        )

    def list_history(self, actor: User, ticket_id: UUID) -> list[TicketHistory]:
        ticket = self._get_accessible_ticket(actor, ticket_id)
        return self._repository.list_history(ticket.id)

    def list_attachments(self, actor: User, ticket_id: UUID) -> list[Attachment]:
        ticket = self._get_accessible_ticket(actor, ticket_id)
        return self._repository.list_attachments(ticket.id)

    def get_attachment(
        self, actor: User, ticket_id: UUID, attachment_id: UUID
    ) -> Attachment:
        ticket = self._get_accessible_ticket(actor, ticket_id)
        attachment = self._repository.get_attachment(ticket.id, attachment_id)
        if attachment is None:
            raise TicketNotFoundError("Pièce jointe introuvable.")
        return attachment

    def get_attachment_download(
        self, actor: User, ticket_id: UUID, attachment_id: UUID
    ) -> tuple[Attachment, Path]:
        attachment = self.get_attachment(actor, ticket_id, attachment_id)
        try:
            path = self._storage.resolve_existing(attachment.file_path)
        except AttachmentFileNotFoundError:
            logger.warning(
                "Attachment file is missing from configured storage (attachment_id=%s)",
                attachment.id,
            )
            raise TicketNotFoundError("Pièce jointe introuvable.") from None
        except AttachmentStorageError:
            logger.error(
                "Attachment storage path was rejected (attachment_id=%s)",
                attachment.id,
            )
            raise TicketNotFoundError("Pièce jointe introuvable.") from None
        return attachment, path

    def list_validations(
        self, actor: User, ticket_id: UUID
    ) -> list[TicketValidation]:
        if not ticket_permissions.can_validate_attachment(actor):
            raise TicketForbiddenError()
        ticket = self._get_accessible_ticket(actor, ticket_id)
        return self._repository.list_validations(ticket.id)

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    def create_ticket(self, actor: User, data: TicketCreate) -> Ticket:
        if not ticket_permissions.can_create_ticket(actor):
            raise TicketForbiddenError("Seuls les demandeurs peuvent créer un ticket.")

        references = normalize_references(data.references_to_declare)
        machine_id = normalize_machine_mold(data.machine_id)
        mold_id = normalize_machine_mold(data.mold_id)

        missing = []
        if data.incident_start_datetime is None:
            missing.append("incident_start_datetime")
        if not machine_id:
            missing.append("machine_id")
        if not mold_id:
            missing.append("mold_id")
        if not references:
            missing.append("references_to_declare")
        if not (data.description or "").strip():
            missing.append("description")
        if missing:
            raise TicketValidationError(
                f"Champs de déclaration DMC manquants: {', '.join(missing)}."
            )

        category_id = self._resolve_default_category_id()
        title = (
            f"Déclaration DMC {DEFAULT_DMC_UAP} – "
            f"{machine_id or '—'} – {mold_id or '—'}"
        )

        # Internal legacy columns stay populated for DB compatibility, but the
        # API only exposes the six UAP1 declaration fields plus workflow data.
        ticket = Ticket(
            title=title,
            description=data.description,
            status=TicketStatus.NOUVEAU,
            category_id=category_id,
            requester_id=actor.id,
            production_line_id=None,
            mold_reference=None,
            problem_date=None,
            incident_start_datetime=data.incident_start_datetime,
            machine_id=machine_id,
            mold_id=mold_id,
            references_to_declare=references,
            incident_type=data.incident_type,
            error_message=data.error_message,
            uap=DEFAULT_DMC_UAP,
            source=TicketSource.APPLICATION,
            declaration_completeness=DeclarationCompleteness.COMPLETE,
            email_subject=None,
            email_sender=None,
            email_received_at=None,
            email_message_id=None,
            email_body=None,
        )
        ticket.declaration_completeness = compute_declaration_completeness(ticket)
        try:
            self._repository.add(ticket)
            self._repository.flush()
            self._repository.add(
                self._make_history(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    action=ACTION_TICKET_CREATED,
                    old_value=None,
                    new_value=ticket.ticket_number,
                )
            )
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError(
                "Impossible de créer le ticket : référence invalide."
            ) from None

        return self._load_ticket(ticket.id)

    def update_ticket(
        self,
        actor: User,
        ticket_id: UUID,
        payload: TicketUpdateRequester | TicketUpdateAdmin,
    ) -> Ticket:
        ticket = self._get_accessible_ticket(actor, ticket_id, for_update=True)
        supplied = set(payload.model_fields_set)
        if not supplied:
            raise TicketValidationError("Aucune modification fournie.")

        if ticket_permissions.is_administrator(actor):
            allowed_fields = ticket_permissions.ADMIN_UPDATE_FIELDS
        elif ticket_permissions.is_requester(actor):
            allowed_fields = ticket_permissions.REQUESTER_UPDATE_FIELDS
        else:
            raise TicketForbiddenError()

        if supplied - allowed_fields:
            raise TicketUnprocessableError("Champ non autorisé pour ce rôle.")

        if not ticket_permissions.can_edit_ticket(actor, ticket):
            raise TicketValidationError(
                "Ce ticket ne peut pas être modifié dans son statut actuel."
            )

        if "assigned_to" in supplied and payload.assigned_to is not None:
            self._require_active_user(payload.assigned_to)

        changes: dict[str, tuple[Any, Any]] = {}
        assignment_change: tuple[UUID | None, UUID | None] | None = None

        for field in sorted(supplied):
            new_value = getattr(payload, field)
            if field in {"machine_id", "mold_id"}:
                new_value = normalize_machine_mold(new_value)
            if field == "references_to_declare":
                new_value = normalize_references(new_value)
            if field == "error_message" and isinstance(new_value, str):
                new_value = new_value.strip() or None
            old_value = getattr(ticket, field)
            if old_value == new_value:
                continue
            setattr(ticket, field, new_value)
            if field == "assigned_to":
                assignment_change = (old_value, new_value)
            else:
                changes[field] = (old_value, new_value)

        # Server-calculated completeness (never client-controlled)
        new_completeness = compute_declaration_completeness(ticket)
        if ticket.declaration_completeness != new_completeness:
            changes["declaration_completeness"] = (ticket.declaration_completeness, new_completeness)
            ticket.declaration_completeness = new_completeness

        if not changes and assignment_change is None:
            return self._load_ticket(ticket.id)

        history_entries: list[TicketHistory] = []
        if changes:
            old_payload = {
                field: _history_value(values[0])
                for field, values in sorted(changes.items())
            }
            new_payload = {
                field: _history_value(values[1])
                for field, values in sorted(changes.items())
            }
            history_entries.append(
                self._make_history(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    action=ACTION_TICKET_UPDATED,
                    old_value=json.dumps(
                        old_payload, ensure_ascii=False, sort_keys=True
                    ),
                    new_value=json.dumps(
                        new_payload, ensure_ascii=False, sort_keys=True
                    ),
                )
            )
        if assignment_change is not None:
            history_entries.append(
                self._make_history(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    action=ACTION_ASSIGNMENT_CHANGED,
                    old_value=_history_value(assignment_change[0]),
                    new_value=_history_value(assignment_change[1]),
                )
            )

        self._repository.add_all(history_entries)
        try:
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError(
                "Mise à jour impossible : référence invalide."
            ) from None

        return self._load_ticket(ticket.id)

    def change_status(
        self,
        actor: User,
        ticket_id: UUID,
        new_status: TicketStatus,
    ) -> Ticket:
        if not ticket_permissions.can_change_status(actor):
            raise TicketForbiddenError()

        ticket = self._get_accessible_ticket(actor, ticket_id, for_update=True)
        if not ticket_permissions.can_transition(ticket.status, new_status):
            raise TicketValidationError("Transition de statut invalide.")

        approved_attachment_ids: list[UUID] | None = None
        if (
            ticket.status is TicketStatus.EN_ATTENTE_VALIDATION
            and new_status is TicketStatus.CLOTURE
        ):
            approved_attachment_ids = self._require_closure_evidence(ticket.id)

        previous_status = ticket.status
        ticket.status = new_status
        status_history_time = datetime.now(UTC)
        history_entries = [
            self._make_history(
                ticket_id=ticket.id,
                actor_id=actor.id,
                action=ACTION_STATUS_CHANGED,
                old_value=previous_status.value,
                new_value=new_status.value,
                created_at=status_history_time,
            )
        ]
        if approved_attachment_ids is not None:
            closure_metadata = {
                "approved_attachment_ids": [
                    str(attachment_id)
                    for attachment_id in approved_attachment_ids
                ],
                "approved_screenshot_count": len(approved_attachment_ids),
                "status": new_status.value,
            }
            history_entries.append(
                self._make_history(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    action=ACTION_TICKET_CLOSED,
                    old_value=None,
                    new_value=json.dumps(
                        closure_metadata, ensure_ascii=False, sort_keys=True
                    ),
                    created_at=status_history_time + timedelta(microseconds=1),
                )
            )
        self._repository.add_all(history_entries)
        try:
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError("Changement de statut impossible.") from None

        return self._load_ticket(ticket.id)

    def cancel_ticket(self, actor: User, ticket_id: UUID) -> None:
        if ticket_permissions.is_administrator(actor):
            ticket = self._load_ticket(ticket_id, for_update=True)
        elif ticket_permissions.is_requester(actor):
            ticket = self._load_ticket(
                ticket_id,
                requester_id=actor.id,
                for_update=True,
            )
        else:
            raise TicketForbiddenError()

        if not ticket_permissions.can_cancel_ticket(actor, ticket):
            raise TicketValidationError(
                "Annulation impossible dans le statut actuel."
            )

        previous_status = ticket.status
        target_status = ticket_permissions.CANCELLATION_TARGET_STATUS
        ticket.status = target_status
        self._repository.add(
            self._make_history(
                ticket_id=ticket.id,
                actor_id=actor.id,
                action=ACTION_TICKET_CANCELLED,
                old_value=previous_status.value,
                new_value=target_status.value,
            )
        )
        try:
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError("Annulation impossible.") from None

    def add_comment(self, actor: User, ticket_id: UUID, data: CommentCreate) -> Comment:
        ticket = self._get_accessible_ticket(actor, ticket_id)
        if not ticket_permissions.can_add_comment(actor, ticket):
            raise TicketNotFoundError()
        if data.is_internal and not ticket_permissions.can_set_internal_comment(actor):
            raise TicketForbiddenError(
                "Seul un administrateur peut créer un commentaire interne."
            )

        comment = Comment(
            ticket_id=ticket.id,
            user_id=actor.id,
            content=data.content,
            is_internal=data.is_internal,
        )
        try:
            self._repository.add(comment)
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError("Impossible d'ajouter le commentaire.") from None

        loaded = self._repository.get_comment(comment.id)
        if loaded is None:
            raise TicketNotFoundError()
        return loaded

    def add_attachment(
        self,
        actor: User,
        ticket_id: UUID,
        *,
        stream: BinaryIO,
        original_filename: str | None,
        declared_content_type: str | None,
    ) -> Attachment:
        if not (
            ticket_permissions.is_administrator(actor)
            or ticket_permissions.is_requester(actor)
        ):
            raise TicketForbiddenError()
        requester_id = (
            None if ticket_permissions.is_administrator(actor) else actor.id
        )
        ticket = self._load_ticket(
            ticket_id,
            requester_id=requester_id,
            for_update=True,
        )
        if not ticket_permissions.can_upload_attachment(actor, ticket):
            raise TicketValidationError(
                "Aucune pièce jointe ne peut être ajoutée à ce ticket dans son statut actuel."
            )

        try:
            saved = self._storage.save(
                stream,
                original_filename=original_filename,
                declared_content_type=declared_content_type,
            )
        except AttachmentFileError as exc:
            raise TicketUnprocessableError(str(exc)) from None
        except AttachmentStorageError:
            raise TicketStorageError() from None

        attachment = Attachment(
            ticket_id=ticket.id,
            uploaded_by=actor.id,
            file_name=saved.file_name,
            stored_name=saved.stored_name,
            file_path=saved.relative_path,
            mime_type=saved.mime_type,
            file_size=saved.file_size,
            attachment_type=ATTACHMENT_TYPE_SCREENSHOT,
        )
        try:
            self._repository.add(attachment)
            self._repository.flush()
            metadata = {
                "attachment_id": str(attachment.id),
                "attachment_type": attachment.attachment_type,
                "file_name": attachment.file_name,
                "file_size": attachment.file_size,
                "mime_type": attachment.mime_type,
            }
            self._repository.add(
                self._make_history(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    action=ACTION_ATTACHMENT_UPLOADED,
                    old_value=None,
                    new_value=json.dumps(
                        metadata, ensure_ascii=False, sort_keys=True
                    ),
                )
            )
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            self._discard_stored_file(saved.relative_path)
            raise TicketValidationError(
                "Impossible d'enregistrer la pièce jointe."
            ) from None
        except Exception:
            self._repository.rollback()
            self._discard_stored_file(saved.relative_path)
            raise

        loaded = self._repository.get_attachment(ticket.id, attachment.id)
        if loaded is None:
            raise TicketStorageError()
        return loaded

    def delete_attachment(
        self, actor: User, ticket_id: UUID, attachment_id: UUID
    ) -> None:
        if not (
            ticket_permissions.is_administrator(actor)
            or ticket_permissions.is_requester(actor)
        ):
            raise TicketForbiddenError()
        requester_id = (
            None if ticket_permissions.is_administrator(actor) else actor.id
        )
        ticket = self._load_ticket(
            ticket_id,
            requester_id=requester_id,
            for_update=True,
        )
        if not ticket_permissions.can_delete_attachment(actor, ticket):
            raise TicketValidationError(
                "Aucune pièce jointe ne peut être supprimée de ce ticket dans son statut actuel."
            )
        attachment = self._repository.lock_attachment(ticket.id, attachment_id)
        if attachment is None:
            raise TicketNotFoundError("Pièce jointe introuvable.")
        validation = self._repository.get_validation(ticket.id, attachment_id)
        if (
            validation is not None
            and validation.status is ValidationStatus.APPROVED
        ):
            raise TicketValidationError(
                "Une pièce jointe validée ne peut pas être supprimée."
            )

        metadata: dict[str, Any] = {
            "attachment_id": str(attachment.id),
            "attachment_type": attachment.attachment_type,
            "file_name": attachment.file_name,
            "file_size": attachment.file_size,
            "mime_type": attachment.mime_type,
        }
        if validation is not None:
            metadata["previous_validation_status"] = validation.status.value
            metadata["previous_validation_comment"] = validation.comment
        history = self._make_history(
            ticket_id=ticket.id,
            actor_id=actor.id,
            action=ACTION_ATTACHMENT_DELETED,
            old_value=json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            new_value=None,
        )
        stored_path = attachment.file_path
        try:
            if validation is not None:
                self._repository.delete(validation)
                self._repository.flush()
            self._repository.delete(attachment)
            self._repository.flush()
            self._repository.add(history)
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError(
                "Impossible de supprimer la pièce jointe."
            ) from None
        except Exception:
            self._repository.rollback()
            raise

        self._discard_stored_file(stored_path)

    def decide_attachment_validation(
        self,
        actor: User,
        ticket_id: UUID,
        attachment_id: UUID,
        *,
        decision: ValidationStatus,
        comment: str | None = None,
    ) -> TicketValidation:
        if not ticket_permissions.can_validate_attachment(actor):
            raise TicketForbiddenError()
        if decision not in {ValidationStatus.APPROVED, ValidationStatus.REJECTED}:
            raise TicketValidationError("Décision de validation invalide.")

        cleaned_comment = comment.strip() if isinstance(comment, str) else None
        cleaned_comment = cleaned_comment or None
        if (
            cleaned_comment is not None
            and len(cleaned_comment) > VALIDATION_COMMENT_MAX_LENGTH
        ):
            raise TicketUnprocessableError(
                "Le commentaire de validation est trop long."
            )
        if decision is ValidationStatus.REJECTED and cleaned_comment is None:
            raise TicketUnprocessableError(
                "Le motif de rejet est obligatoire."
            )

        ticket = self._load_ticket(ticket_id, for_update=True)
        if ticket.status is TicketStatus.CLOTURE:
            raise TicketValidationError(
                "Ticket clôturé : la validation des captures n'est plus possible."
            )
        attachment = self._repository.lock_attachment(ticket.id, attachment_id)
        if attachment is None:
            raise TicketNotFoundError("Pièce jointe introuvable.")
        existing = self._repository.get_validation(ticket.id, attachment_id)
        if existing is not None:
            raise TicketValidationError(
                "Cette pièce jointe a déjà fait l'objet d'une décision de validation."
            )

        validation = TicketValidation(
            ticket_id=ticket.id,
            attachment_id=attachment.id,
            validated_by=actor.id,
            status=decision,
            comment=cleaned_comment,
            validated_at=datetime.now(UTC),
        )
        action = (
            ACTION_ATTACHMENT_VALIDATED
            if decision is ValidationStatus.APPROVED
            else ACTION_ATTACHMENT_REJECTED
        )
        metadata: dict[str, Any] = {
            "attachment_id": str(attachment.id),
            "file_name": attachment.file_name,
            "status": decision.value,
        }
        if cleaned_comment is not None:
            metadata["comment"] = cleaned_comment
        try:
            self._repository.add(validation)
            self._repository.add(
                self._make_history(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    action=action,
                    old_value=None,
                    new_value=json.dumps(
                        metadata, ensure_ascii=False, sort_keys=True
                    ),
                )
            )
            self._repository.commit()
        except IntegrityError:
            self._repository.rollback()
            raise TicketValidationError(
                "Validation déjà enregistrée ou conflit concurrent."
            ) from None
        except Exception:
            self._repository.rollback()
            raise

        loaded = self._repository.get_validation(ticket.id, attachment.id)
        if loaded is None:
            raise TicketNotFoundError("Validation introuvable.")
        return loaded

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _get_accessible_ticket(
        self,
        actor: User,
        ticket_id: UUID,
        *,
        include_details: bool = False,
        for_update: bool = False,
    ) -> Ticket:
        requester_id = None if ticket_permissions.is_administrator(actor) else actor.id
        return self._load_ticket(
            ticket_id,
            requester_id=requester_id,
            include_details=include_details,
            for_update=for_update,
        )

    def _load_ticket(
        self,
        ticket_id: UUID,
        *,
        requester_id: UUID | None = None,
        include_details: bool = False,
        for_update: bool = False,
    ) -> Ticket:
        if for_update:
            ticket = self._repository.lock_ticket(
                ticket_id,
                requester_id=requester_id,
            )
        else:
            ticket = self._repository.get_ticket(
                ticket_id,
                requester_id=requester_id,
                include_details=include_details,
            )
        if ticket is None:
            raise TicketNotFoundError()
        return ticket

    def _resolve_default_category_id(self) -> UUID:
        """Resolve (or create) the internal category used for DMC declarations.

        The requester form only exposes the six UAP1 declaration fields, so the
        internal ``category_id`` is never chosen by the requester.
        """
        category = self._repository.get_category_by_name(DEFAULT_DMC_CATEGORY_NAME)
        if category is None:
            category = Category(
                name=DEFAULT_DMC_CATEGORY_NAME,
                description="Déclaration d'incident DMC — formulaire standard UAP1.",
                is_active=True,
            )
            self._repository.add(category)
            self._repository.flush()
        if not category.is_active:
            raise TicketValidationError(
                "La catégorie de déclaration DMC par défaut est inactive."
            )
        return category.id

    def _require_closure_evidence(self, ticket_id: UUID) -> list[UUID]:
        attachments = self._repository.list_attachments_for_update(ticket_id)
        screenshots = [
            attachment
            for attachment in attachments
            if attachment.attachment_type == ATTACHMENT_TYPE_SCREENSHOT
        ]
        if not screenshots:
            raise TicketClosureError(
                "Clôture impossible : au moins une capture d'écran approuvée est requise."
            )

        approved_ids: list[UUID] = []
        pending_ids: list[UUID] = []
        rejected_ids: list[UUID] = []
        for attachment in screenshots:
            validation = (
                attachment.validations[0]
                if attachment.validations
                else None
            )
            if (
                validation is None
                or validation.status is ValidationStatus.PENDING
            ):
                pending_ids.append(attachment.id)
            elif validation.status is ValidationStatus.REJECTED:
                rejected_ids.append(attachment.id)
            elif validation.status is ValidationStatus.APPROVED:
                approved_ids.append(attachment.id)

        if pending_ids:
            raise TicketClosureError(
                "Clôture impossible : toutes les captures d'écran doivent être examinées avant la clôture (captures en attente de décision)."
            )
        if not approved_ids:
            # If there are rejected screenshots but no approved one, be explicit.
            if rejected_ids:
                raise TicketClosureError(
                    "Clôture impossible : au moins une capture d'écran approuvée est requise (les captures existantes ont été rejetées)."
                )
            raise TicketClosureError(
                "Clôture impossible : au moins une capture d'écran approuvée est requise."
            )
        return approved_ids

    def _discard_stored_file(self, relative_path: str) -> None:
        if not self._storage.delete_file(relative_path):
            logger.error("Attachment file cleanup did not complete successfully")

    def _require_active_user(self, user_id: UUID) -> None:
        user = self._repository.get_user(user_id)
        if user is None or not ticket_permissions.can_assign_user(user):
            raise TicketValidationError(
                "Administrateur assigné introuvable ou inactif."
            )

    @staticmethod
    def _make_history(
        *,
        ticket_id: UUID,
        actor_id: UUID,
        action: str,
        old_value: str | None,
        new_value: str | None,
        created_at: datetime | None = None,
    ) -> TicketHistory:
        return TicketHistory(
            ticket_id=ticket_id,
            user_id=actor_id,
            action=action,
            old_value=old_value,
            new_value=new_value,
            created_at=created_at or datetime.now(UTC),
        )
