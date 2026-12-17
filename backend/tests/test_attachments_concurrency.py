from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import SUPPORTED_IMAGE_MIME_TYPES
from app.models import (
    Attachment,
    Category,
    Role,
    Ticket,
    TicketHistory,
    TicketStatus,
    TicketValidation,
    User,
    ValidationStatus,
)
from app.services.attachment_storage import AttachmentStorage
from app.services.ticket_service import TicketService, TicketValidationError
from tests.factories import (
    make_attachment,
    make_category,
    make_ticket,
    make_user,
)


def _storage(tmp_path: Path) -> AttachmentStorage:
    return AttachmentStorage(
        tmp_path / "uploads",
        max_size_bytes=1024 * 1024,
        allowed_mime_types=SUPPORTED_IMAGE_MIME_TYPES,
    )


def _cleanup(engine: Engine, ticket_id: UUID) -> None:
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            return
        requester_id = ticket.requester_id
        category_id = ticket.category_id
        history_user_ids = list(
            session.execute(
                select(TicketHistory.user_id).where(TicketHistory.ticket_id == ticket_id)
            ).scalars()
        )
        attachment_ids = list(
            session.execute(
                select(Attachment.id).where(Attachment.ticket_id == ticket_id)
            ).scalars()
        )
        validation_user_ids = list(
            session.execute(
                select(TicketValidation.validated_by).where(
                    TicketValidation.ticket_id == ticket_id
                )
            ).scalars()
        )
        session.execute(
            delete(TicketValidation).where(TicketValidation.ticket_id == ticket_id)
        )
        session.execute(
            delete(TicketHistory).where(TicketHistory.ticket_id == ticket_id)
        )
        if attachment_ids:
            session.execute(
                delete(Attachment).where(Attachment.id.in_(attachment_ids))
            )
        session.execute(delete(Ticket).where(Ticket.id == ticket_id))
        session.execute(delete(Category).where(Category.id == category_id))
        user_ids = {requester_id, *history_user_ids, *validation_user_ids}
        session.execute(delete(User).where(User.id.in_(user_ids)))
        session.commit()


def test_concurrent_validation_decisions_record_exactly_one_decision(
    test_engine: Engine,
    tmp_path: Path,
) -> None:
    suffix = uuid4().hex[:10]
    with Session(test_engine) as setup:
        requester = make_user(
            setup,
            username=f"race-requester-{suffix}",
            email=f"race-requester-{suffix}@dmc.local",
        )
        admin = make_user(
            setup,
            username=f"race-admin-{suffix}",
            email=f"race-admin-{suffix}@dmc.local",
            role=Role.ADMINISTRATEUR,
        )
        category = make_category(setup, name=f"Race category {suffix}")
        ticket = make_ticket(
            setup,
            category=category,
            requester=requester,
            status=TicketStatus.EN_ATTENTE_VALIDATION,
        )
        setup.flush()
        attachment = make_attachment(
            setup,
            ticket=ticket,
            uploader=requester,
            file_name="race.png",
            stored_name=f"race-{suffix}.png",
        )
        setup.commit()
        ticket_id = ticket.id
        attachment_id = attachment.id
        admin_id = admin.id

    storage = _storage(tmp_path)
    barrier = Barrier(2)

    def decide() -> str:
        with Session(test_engine) as session:
            actor = session.get(User, admin_id)
            assert actor is not None
            service = TicketService(session, storage=storage)
            barrier.wait()
            try:
                service.decide_attachment_validation(
                    actor,
                    ticket_id,
                    attachment_id,
                    decision=ValidationStatus.APPROVED,
                    comment="Conforme",
                )
            except TicketValidationError as exc:
                return f"error:{exc.detail}"
            return "ok"

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: decide(), range(2)))

        assert results.count("ok") == 1
        assert sum(result.startswith("error:") for result in results) == 1
        with Session(test_engine) as check:
            assert (
                check.execute(
                    select(func.count())
                    .select_from(TicketValidation)
                    .where(TicketValidation.ticket_id == ticket_id)
                ).scalar_one()
                == 1
            )
            assert (
                check.execute(
                    select(func.count())
                    .select_from(TicketHistory)
                    .where(
                        TicketHistory.ticket_id == ticket_id,
                        TicketHistory.action == "ATTACHMENT_VALIDATED",
                    )
                ).scalar_one()
                == 1
            )
            assert check.get(Ticket, ticket_id).status is TicketStatus.EN_ATTENTE_VALIDATION
    finally:
        _cleanup(test_engine, ticket_id)


def test_concurrent_validation_and_closure_never_close_without_approval(
    test_engine: Engine,
    tmp_path: Path,
) -> None:
    suffix = uuid4().hex[:10]
    with Session(test_engine) as setup:
        requester = make_user(
            setup,
            username=f"race-close-requester-{suffix}",
            email=f"race-close-requester-{suffix}@dmc.local",
        )
        admin = make_user(
            setup,
            username=f"race-close-admin-{suffix}",
            email=f"race-close-admin-{suffix}@dmc.local",
            role=Role.ADMINISTRATEUR,
        )
        category = make_category(setup, name=f"Race close category {suffix}")
        ticket = make_ticket(
            setup,
            category=category,
            requester=requester,
            status=TicketStatus.EN_ATTENTE_VALIDATION,
        )
        setup.flush()
        attachment = make_attachment(
            setup,
            ticket=ticket,
            uploader=requester,
            file_name="race-validation.png",
            stored_name=f"race-validation-{suffix}.png",
        )
        setup.commit()
        ticket_id = ticket.id
        attachment_id = attachment.id
        admin_id = admin.id

    storage = _storage(tmp_path)
    barrier = Barrier(2)

    def validate() -> str:
        with Session(test_engine) as session:
            actor = session.get(User, admin_id)
            assert actor is not None
            service = TicketService(session, storage=storage)
            barrier.wait()
            try:
                service.decide_attachment_validation(
                    actor,
                    ticket_id,
                    attachment_id,
                    decision=ValidationStatus.APPROVED,
                    comment="Conforme",
                )
            except TicketValidationError as exc:
                return f"error:{exc.detail}"
            return "ok"

    def close() -> str:
        with Session(test_engine) as session:
            actor = session.get(User, admin_id)
            assert actor is not None
            service = TicketService(session, storage=storage)
            barrier.wait()
            try:
                service.change_status(actor, ticket_id, TicketStatus.CLOTURE)
            except TicketValidationError as exc:
                return f"error:{exc.detail}"
            return "ok"

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            validation_result = executor.submit(validate)
            closure_result = executor.submit(close)
            validated = validation_result.result()
            closed = closure_result.result()

        assert validated == "ok"
        assert closed == "ok" or closed.startswith("error:")
        with Session(test_engine) as check:
            assert (
                check.execute(
                    select(TicketValidation)
                    .where(TicketValidation.attachment_id == attachment_id)
                ).scalar_one().status
                is ValidationStatus.APPROVED
            )
            actions = list(
                check.execute(
                    select(TicketHistory.action)
                    .where(TicketHistory.ticket_id == ticket_id)
                    .order_by(TicketHistory.created_at.asc())
                ).scalars()
            )
            assert "ATTACHMENT_VALIDATED" in actions
            if closed == "ok":
                assert check.get(Ticket, ticket_id).status is TicketStatus.CLOTURE
                assert actions.count("TICKET_CLOSED") == 1
            else:
                assert check.get(Ticket, ticket_id).status is TicketStatus.EN_ATTENTE_VALIDATION
                assert "TICKET_CLOSED" not in actions
    finally:
        _cleanup(test_engine, ticket_id)


def test_concurrent_closures_record_exactly_one_ticket_closed_event(
    test_engine: Engine,
    tmp_path: Path,
) -> None:
    suffix = uuid4().hex[:10]
    with Session(test_engine) as setup:
        requester = make_user(
            setup,
            username=f"close-requester-{suffix}",
            email=f"close-requester-{suffix}@dmc.local",
        )
        admin = make_user(
            setup,
            username=f"close-admin-{suffix}",
            email=f"close-admin-{suffix}@dmc.local",
            role=Role.ADMINISTRATEUR,
        )
        category = make_category(setup, name=f"Close category {suffix}")
        ticket = make_ticket(
            setup,
            category=category,
            requester=requester,
            status=TicketStatus.EN_ATTENTE_VALIDATION,
        )
        setup.flush()
        attachment = make_attachment(
            setup,
            ticket=ticket,
            uploader=requester,
            file_name="approved.png",
            stored_name=f"approved-{suffix}.png",
        )
        setup.flush()
        setup.add(
            TicketValidation(
                ticket_id=ticket.id,
                attachment_id=attachment.id,
                validated_by=admin.id,
                status=ValidationStatus.APPROVED,
                comment="Conforme",
                validated_at=datetime.now(UTC),
            )
        )
        setup.commit()
        ticket_id = ticket.id
        admin_id = admin.id

    storage = _storage(tmp_path)
    barrier = Barrier(2)

    def close() -> str:
        with Session(test_engine) as session:
            actor = session.get(User, admin_id)
            assert actor is not None
            service = TicketService(session, storage=storage)
            barrier.wait()
            try:
                service.change_status(actor, ticket_id, TicketStatus.CLOTURE)
            except TicketValidationError as exc:
                return f"error:{exc.detail}"
            return "ok"

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: close(), range(2)))

        assert results.count("ok") == 1
        assert sum(result.startswith("error:") for result in results) == 1
        with Session(test_engine) as check:
            assert check.get(Ticket, ticket_id).status is TicketStatus.CLOTURE
            actions = list(
                check.execute(
                    select(TicketHistory.action)
                    .where(TicketHistory.ticket_id == ticket_id)
                    .order_by(TicketHistory.created_at.asc())
                ).scalars()
            )
            assert actions == ["STATUS_CHANGED", "TICKET_CLOSED"]
    finally:
        _cleanup(test_engine, ticket_id)
