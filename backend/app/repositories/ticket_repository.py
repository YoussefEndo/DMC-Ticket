from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import String, Text, cast, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.attachment import Attachment
from app.models.category import Category
from app.models.comment import Comment
from app.models.enums import TicketStatus
from app.models.history import TicketHistory
from app.models.ticket import Ticket
from app.models.user import User
from app.models.validation import TicketValidation

SORT_COLUMNS = {
    "created_at": Ticket.created_at,
    "updated_at": Ticket.updated_at,
    "ticket_number": Ticket.ticket_number,
    "status": Ticket.status,
}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class TicketRepository:
    """Database access for tickets and their related audit/comment data."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_ticket(
        self,
        ticket_id: UUID,
        *,
        requester_id: UUID | None = None,
    ) -> Ticket | None:
        statement = select(Ticket).where(Ticket.id == ticket_id)
        if requester_id is not None:
            statement = statement.where(Ticket.requester_id == requester_id)
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
        return self._session.execute(statement).scalar_one_or_none()

    def get_ticket(
        self,
        ticket_id: UUID,
        *,
        requester_id: UUID | None = None,
        include_details: bool = False,
    ) -> Ticket | None:
        statement = select(Ticket).where(Ticket.id == ticket_id)
        if requester_id is not None:
            statement = statement.where(Ticket.requester_id == requester_id)

        statement = statement.options(
            joinedload(Ticket.requester),
            joinedload(Ticket.assignee),
        )
        if include_details:
            statement = statement.options(
                selectinload(Ticket.attachments).joinedload(Attachment.uploader),
                selectinload(Ticket.attachments)
                .selectinload(Attachment.validations)
                .joinedload(TicketValidation.validator),
            )
        statement = statement.execution_options(populate_existing=True)
        return self._session.execute(statement).scalar_one_or_none()

    def _build_ticket_filters(
        self,
        *,
        requester_id: UUID | None = None,
        status: TicketStatus | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        search: str | None = None,
        machine_id: str | None = None,
        mold_id: str | None = None,
        reference: str | None = None,
        incident_from: datetime | None = None,
        incident_to: datetime | None = None,
    ) -> list:
        filters = []
        if requester_id is not None:
            filters.append(Ticket.requester_id == requester_id)
        if status is not None:
            filters.append(Ticket.status == status)
        if created_from is not None:
            filters.append(Ticket.created_at >= created_from)
        if created_to is not None:
            filters.append(Ticket.created_at <= created_to)
        if incident_from is not None:
            filters.append(Ticket.incident_start_datetime >= incident_from)
        if incident_to is not None:
            filters.append(Ticket.incident_start_datetime <= incident_to)
        if machine_id:
            filters.append(func.upper(Ticket.machine_id) == machine_id.upper())
        if mold_id:
            filters.append(func.upper(Ticket.mold_id) == mold_id.upper())
        if reference:
            pattern = f"%{_escape_like(reference)}%"
            filters.append(cast(Ticket.references_to_declare, Text).ilike(pattern, escape="\\"))
        if search:
            pattern = f"%{_escape_like(search)}%"
            filters.append(
                or_(
                    Ticket.ticket_number.ilike(pattern, escape="\\"),
                    Ticket.title.ilike(pattern, escape="\\"),
                    Ticket.description.ilike(pattern, escape="\\"),
                    Ticket.machine_id.ilike(pattern, escape="\\"),
                    Ticket.mold_id.ilike(pattern, escape="\\"),
                )
            )
        return filters

    def list_tickets(
        self,
        *,
        requester_id: UUID | None,
        status: TicketStatus | None,
        created_from: datetime | None,
        created_to: datetime | None,
        search: str | None,
        sort_by: str,
        sort_order: str,
        page: int,
        page_size: int,
        machine_id: str | None = None,
        mold_id: str | None = None,
        reference: str | None = None,
        incident_from: datetime | None = None,
        incident_to: datetime | None = None,
    ) -> tuple[list[Ticket], int]:
        filters = self._build_ticket_filters(
            requester_id=requester_id,
            status=status,
            created_from=created_from,
            created_to=created_to,
            search=search,
            machine_id=machine_id,
            mold_id=mold_id,
            reference=reference,
            incident_from=incident_from,
            incident_to=incident_to,
        )

        count_statement = select(func.count()).select_from(Ticket)
        if filters:
            count_statement = count_statement.where(*filters)
        total = self._session.execute(count_statement).scalar_one()

        sort_column = SORT_COLUMNS[sort_by]
        primary_order = (
            sort_column.asc() if sort_order == "asc" else sort_column.desc()
        )
        statement = select(Ticket)
        if filters:
            statement = statement.where(*filters)
        statement = (
            statement.options(
                joinedload(Ticket.requester),
                joinedload(Ticket.assignee),
            )
            .order_by(primary_order, Ticket.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .execution_options(populate_existing=True)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total

    def get_category_by_name(self, name: str) -> Category | None:
        statement = select(Category).where(Category.name == name)
        return self._session.execute(statement).scalar_one_or_none()

    def get_user(self, user_id: UUID) -> User | None:
        return self._session.get(User, user_id, populate_existing=True)

    def get_dmc_summary(
        self,
        *,
        requester_id: UUID | None = None,
        status: TicketStatus | None = None,
        machine_id: str | None = None,
        mold_id: str | None = None,
        reference: str | None = None,
        incident_from: datetime | None = None,
        incident_to: datetime | None = None,
    ) -> dict:
        filters = self._build_ticket_filters(
            requester_id=requester_id,
            status=status,
            machine_id=machine_id.strip() if machine_id else None,
            mold_id=mold_id.strip() if mold_id else None,
            reference=reference.strip() if reference else None,
            incident_from=incident_from,
            incident_to=incident_to,
        )

        def count_where(*extra):
            stmt = select(func.count()).select_from(Ticket)
            all_filters = list(filters) + list(extra)
            if all_filters:
                stmt = stmt.where(*all_filters)
            return int(self._session.execute(stmt).scalar_one())

        total = count_where()

        by_machine_stmt = select(Ticket.machine_id, func.count()).select_from(Ticket).where(Ticket.machine_id.is_not(None))
        if filters:
            by_machine_stmt = by_machine_stmt.where(*filters)
        by_machine_stmt = by_machine_stmt.group_by(Ticket.machine_id).order_by(func.count().desc(), Ticket.machine_id.asc()).limit(10)
        by_machine = [{"machine_id": m, "count": int(c)} for m, c in self._session.execute(by_machine_stmt).all()]

        by_mold_stmt = select(Ticket.mold_id, func.count()).select_from(Ticket).where(Ticket.mold_id.is_not(None))
        if filters:
            by_mold_stmt = by_mold_stmt.where(*filters)
        by_mold_stmt = by_mold_stmt.group_by(Ticket.mold_id).order_by(func.count().desc(), Ticket.mold_id.asc()).limit(10)
        by_mold = [{"mold_id": m, "count": int(c)} for m, c in self._session.execute(by_mold_stmt).all()]

        # by status
        by_status = {s.value: 0 for s in TicketStatus}
        st_stmt = select(Ticket.status, func.count()).select_from(Ticket)
        if filters:
            st_stmt = st_stmt.where(*filters)
        st_stmt = st_stmt.group_by(Ticket.status)
        for s, c in self._session.execute(st_stmt).all():
            by_status[s.value] = int(c)

        # monthly evolution (last 12 months)
        month_expr = func.date_trunc('month', Ticket.created_at)
        m_stmt = select(month_expr.label('month'), func.count()).select_from(Ticket)
        if filters:
            m_stmt = m_stmt.where(*filters)
        m_stmt = m_stmt.group_by(month_expr).order_by(month_expr.asc())
        monthly = []
        for month, c in self._session.execute(m_stmt).all():
            label = month.strftime('%Y-%m') if hasattr(month, 'strftime') else str(month)[:7]
            monthly.append({"month": label, "count": int(c)})
        monthly = monthly[-12:]

        return {
            "total": total,
            "resolved": count_where(Ticket.status == TicketStatus.CLOTURE),
            "by_machine": by_machine,
            "by_mold": by_mold,
            "by_status": [{"status": k, "count": v} for k, v in by_status.items()],
            "monthly": monthly,
        }

    def list_comments(
        self,
        ticket_id: UUID,
        *,
        include_internal: bool,
    ) -> list[Comment]:
        statement = select(Comment).where(Comment.ticket_id == ticket_id)
        if not include_internal:
            statement = statement.where(Comment.is_internal.is_(False))
        statement = (
            statement.options(joinedload(Comment.user))
            .order_by(Comment.created_at.asc(), Comment.id.asc())
            .execution_options(populate_existing=True)
        )
        return list(self._session.execute(statement).scalars().all())

    def get_comment(self, comment_id: UUID) -> Comment | None:
        statement = (
            select(Comment)
            .where(Comment.id == comment_id)
            .options(joinedload(Comment.user))
            .execution_options(populate_existing=True)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def list_history(self, ticket_id: UUID) -> list[TicketHistory]:
        statement = (
            select(TicketHistory)
            .where(TicketHistory.ticket_id == ticket_id)
            .options(joinedload(TicketHistory.user))
            .order_by(TicketHistory.created_at.asc(), TicketHistory.id.asc())
            .execution_options(populate_existing=True)
        )
        return list(self._session.execute(statement).scalars().all())

    def list_attachments(self, ticket_id: UUID) -> list[Attachment]:
        statement = (
            select(Attachment)
            .where(Attachment.ticket_id == ticket_id)
            .options(
                joinedload(Attachment.uploader),
                selectinload(Attachment.validations).joinedload(
                    TicketValidation.validator
                ),
            )
            .order_by(Attachment.created_at.asc(), Attachment.id.asc())
            .execution_options(populate_existing=True)
        )
        return list(self._session.execute(statement).scalars().all())

    def get_attachment(
        self, ticket_id: UUID, attachment_id: UUID
    ) -> Attachment | None:
        statement = (
            select(Attachment)
            .where(
                Attachment.ticket_id == ticket_id,
                Attachment.id == attachment_id,
            )
            .options(
                joinedload(Attachment.uploader),
                selectinload(Attachment.validations).joinedload(
                    TicketValidation.validator
                ),
            )
            .execution_options(populate_existing=True)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def lock_attachment(
        self, ticket_id: UUID, attachment_id: UUID
    ) -> Attachment | None:
        statement = (
            select(Attachment)
            .where(
                Attachment.ticket_id == ticket_id,
                Attachment.id == attachment_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def list_attachments_for_update(self, ticket_id: UUID) -> list[Attachment]:
        statement = (
            select(Attachment)
            .where(Attachment.ticket_id == ticket_id)
            .options(selectinload(Attachment.validations))
            .order_by(Attachment.created_at.asc(), Attachment.id.asc())
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return list(self._session.execute(statement).scalars().all())

    def list_validations(self, ticket_id: UUID) -> list[TicketValidation]:
        statement = (
            select(TicketValidation)
            .where(TicketValidation.ticket_id == ticket_id)
            .options(joinedload(TicketValidation.validator))
            .order_by(TicketValidation.created_at.asc(), TicketValidation.id.asc())
            .execution_options(populate_existing=True)
        )
        return list(self._session.execute(statement).scalars().all())

    def get_validation(
        self, ticket_id: UUID, attachment_id: UUID
    ) -> TicketValidation | None:
        statement = (
            select(TicketValidation)
            .where(
                TicketValidation.ticket_id == ticket_id,
                TicketValidation.attachment_id == attachment_id,
            )
            .options(joinedload(TicketValidation.validator))
            .execution_options(populate_existing=True)
        )
        return self._session.execute(statement).scalar_one_or_none()

    def delete(self, instance: object) -> None:
        self._session.delete(instance)

    def add(self, instance: object) -> None:
        self._session.add(instance)

    def add_all(self, instances: Sequence[object]) -> None:
        self._session.add_all(list(instances))

    def flush(self) -> None:
        self._session.flush()

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()
