from datetime import datetime
from uuid import UUID

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from app.api.deps import (
    get_current_user,
    get_ticket_service,
    require_csrf,
    require_role,
)
from app.core.config import SUPPORTED_IMAGE_MIME_TYPES
from app.models.attachment import Attachment
from app.models.comment import Comment
from app.models.enums import Role, TicketStatus, ValidationStatus
from app.models.ticket import Ticket
from app.models.user import User
from app.models.validation import TicketValidation
from app.schemas.ticket import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    AttachmentListResponse,
    AttachmentRead,
    AttachmentRejectionDecision,
    AttachmentValidationDecision,
    AttachmentValidationListResponse,
    AttachmentValidationRead,
    CommentCreate,
    CommentRead,
    SortField,
    SortOrder,
    TicketCreate,
    TicketDetailRead,
    TicketHistoryRead,
    TicketListResponse,
    TicketRead,
    TicketStatusUpdate,
    TicketUpdateAdmin,
    TicketUpdateRequester,
)
from app.services.attachment_storage import safe_download_filename
from app.services.ticket_service import TicketService

router = APIRouter(prefix="/tickets", tags=["Tickets"])


def _reject_removed_production_filter(request: Request) -> None:
    if "production_validation_status" in request.query_params:
        raise HTTPException(
            status_code=422,
            detail=(
                "Le filtre production_validation_status n'est plus supporté. "
                "Utilisez le statut EN_ATTENTE_VALIDATION."
            ),
        )


def _to_ticket_read(ticket: Ticket) -> TicketRead:
    return TicketRead.model_validate(ticket)


def _to_attachment_read(attachment: Attachment) -> AttachmentRead:
    validation = None
    validations = getattr(attachment, "validations", None) or []
    if validations:
        latest = sorted(
            validations,
            key=lambda item: (item.validated_at or item.created_at, item.created_at, item.id),
        )[-1]
        validation = {
            "status": latest.status,
            "comment": latest.comment,
            "validated_at": latest.validated_at,
        }
    return AttachmentRead.model_validate({**{
        "id": attachment.id,
        "ticket_id": attachment.ticket_id,
        "file_name": attachment.file_name,
        "mime_type": attachment.mime_type,
        "file_size": attachment.file_size,
        "attachment_type": attachment.attachment_type,
        "uploader": attachment.uploader,
        "created_at": attachment.created_at,
        "validation": validation,
    }})


def _to_validation_read(validation: TicketValidation) -> AttachmentValidationRead:
    return AttachmentValidationRead.model_validate(validation)


def _to_ticket_detail(ticket: Ticket, comments: list[Comment]) -> TicketDetailRead:
    base = TicketRead.model_validate(ticket)
    attachments = sorted(
        ticket.attachments,
        key=lambda attachment: (attachment.created_at, attachment.id),
    )
    return TicketDetailRead(
        **base.model_dump(),
        attachments=[_to_attachment_read(item) for item in attachments],
        comments=[CommentRead.model_validate(comment) for comment in comments],
    )


@router.get(
    "/dashboard-summary",
    summary="Synthèse dashboard DMC",
)
def get_dmc_dashboard_summary(
    request: Request,
    status_filter: TicketStatus | None = Query(default=None, alias="status"),
    machine_id: str | None = Query(default=None, max_length=50),
    mold_id: str | None = Query(default=None, max_length=50),
    reference: str | None = Query(default=None, max_length=120),
    incident_from: datetime | None = Query(default=None),
    incident_to: datetime | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> dict:
    _reject_removed_production_filter(request)
    return service.get_dmc_dashboard_summary(
        current_user,
        status=status_filter,
        machine_id=machine_id,
        mold_id=mold_id,
        reference=reference,
        incident_from=incident_from,
        incident_to=incident_to,
    )


@router.get(
    "",
    response_model=TicketListResponse,
    summary="Lister les tickets accessibles",
)
def list_tickets(
    request: Request,
    status_filter: TicketStatus | None = Query(default=None, alias="status"),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    machine_id: str | None = Query(default=None, max_length=50),
    mold_id: str | None = Query(default=None, max_length=50),
    reference: str | None = Query(default=None, max_length=120),
    incident_from: datetime | None = Query(default=None),
    incident_to: datetime | None = Query(default=None),
    sort_by: SortField = Query(default="created_at"),
    sort_order: SortOrder = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> TicketListResponse:
    _reject_removed_production_filter(request)
    items, total = service.list_tickets(
        current_user,
        status=status_filter,
        created_from=created_from,
        created_to=created_to,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
        machine_id=machine_id,
        mold_id=mold_id,
        reference=reference,
        incident_from=incident_from,
        incident_to=incident_to,
    )
    total_pages = (total + page_size - 1) // page_size if total else 0
    return TicketListResponse(
        items=[_to_ticket_read(ticket) for ticket in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post(
    "",
    response_model=TicketRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un ticket",
)
def create_ticket(
    payload: TicketCreate,
    current_user: User = Depends(require_role(Role.DEMANDEUR)),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> TicketRead:
    ticket = service.create_ticket(current_user, payload)
    return _to_ticket_read(ticket)


@router.get(
    "/{ticket_id}",
    response_model=TicketDetailRead,
    summary="Consulter le détail d'un ticket",
)
def get_ticket(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> TicketDetailRead:
    ticket, comments = service.get_ticket_detail(current_user, ticket_id)
    return _to_ticket_detail(ticket, comments)


@router.patch(
    "/{ticket_id}",
    response_model=TicketRead,
    summary="Modifier un ticket",
)
def update_ticket(
    ticket_id: UUID,
    payload: TicketUpdateRequester | TicketUpdateAdmin,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> TicketRead:
    ticket = service.update_ticket(current_user, ticket_id, payload)
    return _to_ticket_read(ticket)


@router.post(
    "/{ticket_id}/cancel",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Annuler un ticket",
)
def cancel_ticket(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> Response:
    service.cancel_ticket(current_user, ticket_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{ticket_id}/status",
    response_model=TicketRead,
    summary="Changer le statut d'un ticket",
)
def change_ticket_status(
    ticket_id: UUID,
    payload: TicketStatusUpdate,
    current_user: User = Depends(require_role(Role.ADMINISTRATEUR)),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> TicketRead:
    ticket = service.change_status(current_user, ticket_id, payload.status)
    return _to_ticket_read(ticket)


@router.get(
    "/{ticket_id}/comments",
    response_model=list[CommentRead],
    summary="Lister les commentaires d'un ticket",
)
def list_ticket_comments(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> list[CommentRead]:
    comments = service.list_comments(current_user, ticket_id)
    return [CommentRead.model_validate(comment) for comment in comments]


@router.post(
    "/{ticket_id}/comments",
    response_model=CommentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter un commentaire à un ticket",
)
def add_ticket_comment(
    ticket_id: UUID,
    payload: CommentCreate,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> CommentRead:
    comment = service.add_comment(current_user, ticket_id, payload)
    return CommentRead.model_validate(comment)


@router.get(
    "/{ticket_id}/history",
    response_model=list[TicketHistoryRead],
    summary="Consulter l'historique d'un ticket",
)
def list_ticket_history(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> list[TicketHistoryRead]:
    history = service.list_history(current_user, ticket_id)
    return [TicketHistoryRead.model_validate(entry) for entry in history]


@router.post(
    "/{ticket_id}/attachments",
    response_model=AttachmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Téléverser une capture d'écran justificative",
)
def upload_ticket_attachment(
    ticket_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> AttachmentRead:
    attachment = service.add_attachment(
        current_user,
        ticket_id,
        stream=file.file,
        original_filename=file.filename,
        declared_content_type=file.content_type,
    )
    return _to_attachment_read(attachment)


@router.get(
    "/{ticket_id}/attachments",
    response_model=AttachmentListResponse,
    summary="Lister les pièces jointes d'un ticket",
)
def list_ticket_attachments(
    ticket_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> AttachmentListResponse:
    attachments = service.list_attachments(current_user, ticket_id)
    return AttachmentListResponse(
        items=[_to_attachment_read(attachment) for attachment in attachments],
        total=len(attachments),
    )


@router.get(
    "/{ticket_id}/attachments/{attachment_id}",
    response_model=AttachmentRead,
    summary="Consulter les métadonnées d'une pièce jointe",
)
def get_ticket_attachment(
    ticket_id: UUID,
    attachment_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> AttachmentRead:
    attachment = service.get_attachment(current_user, ticket_id, attachment_id)
    return _to_attachment_read(attachment)


@router.get(
    "/{ticket_id}/attachments/{attachment_id}/download",
    response_class=FileResponse,
    summary="Télécharger une pièce jointe",
)
def download_ticket_attachment(
    ticket_id: UUID,
    attachment_id: UUID,
    current_user: User = Depends(get_current_user),
    service: TicketService = Depends(get_ticket_service),
) -> FileResponse:
    attachment, path = service.get_attachment_download(
        current_user, ticket_id, attachment_id
    )
    media_type = (
        attachment.mime_type
        if attachment.mime_type in SUPPORTED_IMAGE_MIME_TYPES
        else "application/octet-stream"
    )
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=safe_download_filename(attachment.file_name),
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
        },
    )


@router.delete(
    "/{ticket_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une pièce jointe non validée",
)
def delete_ticket_attachment(
    ticket_id: UUID,
    attachment_id: UUID,
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> Response:
    service.delete_attachment(current_user, ticket_id, attachment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{ticket_id}/validations",
    response_model=AttachmentValidationListResponse,
    summary="Lister les validations des captures d'un ticket",
)
def list_ticket_validations(
    ticket_id: UUID,
    current_user: User = Depends(require_role(Role.ADMINISTRATEUR)),
    service: TicketService = Depends(get_ticket_service),
) -> AttachmentValidationListResponse:
    validations = service.list_validations(current_user, ticket_id)
    return AttachmentValidationListResponse(
        items=[_to_validation_read(validation) for validation in validations],
        total=len(validations),
    )


@router.post(
    "/{ticket_id}/attachments/{attachment_id}/validate",
    response_model=AttachmentValidationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Valider une capture d'écran",
)
def validate_ticket_attachment(
    ticket_id: UUID,
    attachment_id: UUID,
    payload: AttachmentValidationDecision | None = Body(default=None),
    current_user: User = Depends(require_role(Role.ADMINISTRATEUR)),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> AttachmentValidationRead:
    validation = service.decide_attachment_validation(
        current_user,
        ticket_id,
        attachment_id,
        decision=ValidationStatus.APPROVED,
        comment=payload.comment if payload is not None else None,
    )
    return _to_validation_read(validation)


@router.post(
    "/{ticket_id}/attachments/{attachment_id}/reject",
    response_model=AttachmentValidationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Rejeter une capture d'écran avec motif obligatoire",
)
def reject_ticket_attachment(
    ticket_id: UUID,
    attachment_id: UUID,
    payload: AttachmentRejectionDecision,
    current_user: User = Depends(require_role(Role.ADMINISTRATEUR)),
    _csrf: None = Depends(require_csrf),
    service: TicketService = Depends(get_ticket_service),
) -> AttachmentValidationRead:
    validation = service.decide_attachment_validation(
        current_user,
        ticket_id,
        attachment_id,
        decision=ValidationStatus.REJECTED,
        comment=payload.comment,
    )
    return _to_validation_read(validation)
