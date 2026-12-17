from app.models.enums import Role, TicketStatus
from app.models.ticket import Ticket
from app.models.user import User

REQUESTER_EDITABLE_STATUSES = frozenset({TicketStatus.NOUVEAU})
REQUESTER_CANCELLABLE_STATUSES = frozenset(
    {TicketStatus.NOUVEAU, TicketStatus.EN_COURS}
)
ADMIN_EDITABLE_STATUSES = frozenset(
    {
        TicketStatus.NOUVEAU,
        TicketStatus.EN_COURS,
        TicketStatus.EN_ATTENTE_VALIDATION,
    }
)
ADMIN_CANCELLABLE_STATUSES = ADMIN_EDITABLE_STATUSES
# No dedicated cancellation status exists in the Phase 02 schema. Cancellation
# therefore closes the ticket with the existing terminal CLOTURE status while
# recording a distinct TICKET_CANCELLED audit action.
CANCELLATION_TARGET_STATUS = TicketStatus.CLOTURE

REQUESTER_UPDATE_FIELDS = frozenset(
    {
        # Six-field UAP1 DMC declaration (editable while ticket is editable)
        "incident_start_datetime",
        "machine_id",
        "mold_id",
        "references_to_declare",
        "description",
        "error_message",
    }
)
ADMIN_UPDATE_FIELDS = REQUESTER_UPDATE_FIELDS | {"assigned_to", "incident_type"}

STATUS_TRANSITIONS: dict[TicketStatus, frozenset[TicketStatus]] = {
    TicketStatus.NOUVEAU: frozenset({TicketStatus.EN_COURS}),
    TicketStatus.EN_COURS: frozenset({TicketStatus.EN_ATTENTE_VALIDATION}),
    TicketStatus.EN_ATTENTE_VALIDATION: frozenset({TicketStatus.CLOTURE}),
    TicketStatus.CLOTURE: frozenset(),
}


def is_administrator(user: User) -> bool:
    return user.role is Role.ADMINISTRATEUR


def is_requester(user: User) -> bool:
    return user.role is Role.DEMANDEUR


def owns_ticket(user: User, ticket: Ticket) -> bool:
    return ticket.requester_id == user.id


def can_create_ticket(user: User) -> bool:
    return is_requester(user)


def can_view_ticket(user: User, ticket: Ticket) -> bool:
    return is_administrator(user) or owns_ticket(user, ticket)


def can_edit_ticket(user: User, ticket: Ticket) -> bool:
    if is_administrator(user):
        return ticket.status in ADMIN_EDITABLE_STATUSES
    return owns_ticket(user, ticket) and ticket.status in REQUESTER_EDITABLE_STATUSES


def can_cancel_ticket(user: User, ticket: Ticket) -> bool:
    if is_administrator(user):
        return ticket.status in ADMIN_CANCELLABLE_STATUSES
    return owns_ticket(user, ticket) and ticket.status in REQUESTER_CANCELLABLE_STATUSES


def can_change_status(user: User) -> bool:
    return is_administrator(user)


ATTACHMENT_ACTIVE_STATUSES = frozenset(
    {
        TicketStatus.NOUVEAU,
        TicketStatus.EN_COURS,
        TicketStatus.EN_ATTENTE_VALIDATION,
    }
)


def can_access_attachments(user: User, ticket: Ticket) -> bool:
    return can_view_ticket(user, ticket)


def can_upload_attachment(user: User, ticket: Ticket) -> bool:
    return can_view_ticket(user, ticket) and ticket.status in ATTACHMENT_ACTIVE_STATUSES


def can_delete_attachment(user: User, ticket: Ticket) -> bool:
    return can_upload_attachment(user, ticket)


def can_validate_attachment(user: User) -> bool:
    return is_administrator(user)


def can_view_internal_comments(user: User) -> bool:
    return is_administrator(user)


def can_add_comment(user: User, ticket: Ticket) -> bool:
    return can_view_ticket(user, ticket)


def can_set_internal_comment(user: User) -> bool:
    return is_administrator(user)


def can_assign_user(user: User) -> bool:
    return user.role is Role.ADMINISTRATEUR and user.is_active


def can_transition(current: TicketStatus, target: TicketStatus) -> bool:
    if current is target:
        return False
    return target in STATUS_TRANSITIONS.get(current, frozenset())
