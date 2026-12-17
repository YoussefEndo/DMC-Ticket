import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Comment,
    Role,
    Ticket,
    TicketHistory,
    TicketStatus,
    TicketValidation,
    User,
    ValidationStatus,
)
from tests.factories import (
    make_attachment,
    make_category,
    make_production_line,
    make_ticket,
    make_user,
)


def test_create_complete_ticket_graph(db_session: Session) -> None:
    requester = make_user(db_session, username="demandeur", email="demandeur@dmc.local")
    admin = make_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        full_name="Administrateur Test",
        role=Role.ADMINISTRATEUR,
    )
    category = make_category(db_session)
    production_line = make_production_line(db_session)

    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        assignee=admin,
        production_line=production_line,
        title="Moule M-204 non déclaré",
        mold_reference="M-204",
    )
    db_session.flush()

    attachment = make_attachment(
        db_session,
        ticket=ticket,
        uploader=admin,
        file_name="preuve.png",
        stored_name="capture-preuve.png",
    )
    comment = Comment(
        ticket=ticket,
        user=admin,
        content="Contrôle interne effectué.",
        is_internal=True,
    )
    history = TicketHistory(
        ticket=ticket,
        user=admin,
        action="STATUS_CHANGE",
        old_value=TicketStatus.NOUVEAU.value,
        new_value=TicketStatus.EN_COURS.value,
    )
    validation = TicketValidation(
        ticket=ticket,
        attachment=attachment,
        validator=admin,
        status=ValidationStatus.APPROVED,
        comment="Capture conforme.",
        validated_at=datetime.now(UTC),
    )
    db_session.add_all([attachment, comment, history, validation])
    db_session.flush()

    assert isinstance(ticket.id, uuid.UUID)
    assert ticket.ticket_number == "DMC-000001"
    assert ticket.status is TicketStatus.NOUVEAU
    assert ticket.problem_date == date(2026, 1, 15)
    assert ticket.created_at.tzinfo is not None
    assert ticket.updated_at.tzinfo is not None
    assert isinstance(attachment.id, uuid.UUID)
    assert validation.status is ValidationStatus.APPROVED

    db_session.expire_all()
    loaded = db_session.get(Ticket, ticket.id)

    assert loaded is not None
    assert loaded.category.name == category.name
    assert loaded.requester.username == "demandeur"
    assert loaded.assignee is not None
    assert loaded.assignee.username == "admin"
    assert loaded.production_line is not None
    assert loaded.production_line.name == "Ligne A"
    assert [item.id for item in loaded.attachments] == [attachment.id]
    assert loaded.comments[0].is_internal is True
    assert loaded.history_entries[0].action == "STATUS_CHANGE"
    assert loaded.validations[0].attachment_id == attachment.id
    assert loaded.validations[0].validator.username == "admin"

    loaded_requester = db_session.get(User, requester.id)
    assert loaded_requester is not None
    assert [item.id for item in loaded_requester.requested_tickets] == [ticket.id]


def test_ticket_numbers_are_sequential_and_unique(db_session: Session) -> None:
    requester = make_user(db_session)
    category = make_category(db_session)
    db_session.flush()

    tickets: list[Ticket] = []
    for index in range(3):
        ticket = make_ticket(
            db_session,
            category=category,
            requester=requester,
            title=f"Ticket {index + 1}",
        )
        db_session.flush()
        tickets.append(ticket)

    numbers = [ticket.ticket_number for ticket in tickets]
    assert numbers == ["DMC-000001", "DMC-000002", "DMC-000003"]
    assert len(set(numbers)) == len(numbers)

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            duplicate = Ticket(
                ticket_number="DMC-000001",
                title="Doublon",
                description="Numéro déjà utilisé",
                category=category,
                requester=requester,
            )
            db_session.add(duplicate)
            db_session.flush()


def test_required_ticket_fields(db_session: Session) -> None:
    requester = make_user(db_session)
    category = make_category(db_session)
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Ticket(
                    title=None,
                    description="Titre manquant",
                    category=category,
                    requester=requester,
                )
            )
            db_session.flush()


def test_required_user_fields(db_session: Session) -> None:
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                User(
                    full_name="Utilisateur incomplet",
                    username="incomplet",
                    email=None,
                )
            )
            db_session.flush()


def test_unique_user_username_and_email(db_session: Session) -> None:
    make_user(db_session)
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            make_user(
                db_session,
                username="demandeur",
                email="autre@dmc.local",
            )
            db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            make_user(
                db_session,
                username="autre",
                email="demandeur@dmc.local",
            )
            db_session.flush()


def test_category_name_is_unique(db_session: Session) -> None:
    make_category(db_session)
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            make_category(db_session)
            db_session.flush()


def test_category_is_deactivated_and_cannot_be_deleted_when_referenced(
    db_session: Session,
) -> None:
    requester = make_user(db_session)
    category = make_category(db_session)
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()

    category.is_active = False
    db_session.flush()
    assert category.is_active is False

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                text("DELETE FROM categories WHERE id = :category_id"),
                {"category_id": str(category.id)},
            )

    db_session.expire_all()
    assert db_session.get(Ticket, ticket.id) is not None
