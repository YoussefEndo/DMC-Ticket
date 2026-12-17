import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Index, JSON, Sequence, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    DeclarationCompleteness,
    IncidentType,
    ProductionValidationStatus,
    TicketSource,
    TicketStatus,
)
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.attachment import Attachment
    from app.models.category import Category
    from app.models.comment import Comment
    from app.models.history import TicketHistory
    from app.models.production_line import ProductionLine
    from app.models.user import User
    from app.models.validation import TicketValidation

ticket_number_sequence = Sequence(
    "ticket_number_seq",
    start=1,
    metadata=Base.metadata,
)


class Ticket(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tickets"
    __table_args__ = (
        Index("ix_tickets_created_at", "created_at"),
        Index("ix_tickets_machine_id", "machine_id"),
        Index("ix_tickets_mold_id", "mold_id"),
        Index("ix_tickets_incident_start_datetime", "incident_start_datetime"),
        Index("ix_tickets_email_message_id", "email_message_id", unique=True, postgresql_where=text("email_message_id IS NOT NULL")),
    )

    ticket_number: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        unique=True,
        index=True,
        server_default=text(
            "'DMC-' || lpad(nextval('ticket_number_seq')::text, 6, '0')"
        ),
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[TicketStatus] = mapped_column(
        Enum(
            TicketStatus,
            name="ticket_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
        ),
        nullable=False,
        default=TicketStatus.NOUVEAU,
        server_default=TicketStatus.NOUVEAU.value,
        index=True,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    production_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_lines.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    mold_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    problem_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    # DMC UAP1 incident declaration (Phase 07) - nullable for legacy tickets
    incident_start_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    machine_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    mold_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    references_to_declare: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    incident_type: Mapped[IncidentType | None] = mapped_column(
        Enum(IncidentType, name="incident_type", native_enum=False, create_constraint=True, validate_strings=True),
        nullable=True,
        index=True,
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    uap: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    source: Mapped[TicketSource] = mapped_column(
        Enum(TicketSource, name="ticket_source", native_enum=False, create_constraint=True, validate_strings=True),
        nullable=False,
        default=TicketSource.APPLICATION,
        server_default=TicketSource.APPLICATION.value,
        index=True,
    )
    declaration_completeness: Mapped[DeclarationCompleteness] = mapped_column(
        Enum(DeclarationCompleteness, name="declaration_completeness", native_enum=False, create_constraint=True, validate_strings=True),
        nullable=False,
        default=DeclarationCompleteness.COMPLETE,
        server_default=DeclarationCompleteness.COMPLETE.value,
        index=True,
    )
    email_subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    email_sender: Mapped[str | None] = mapped_column(String(320), nullable=True)
    email_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_body: Mapped[str | None] = mapped_column(Text, nullable=True)

    root_cause: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrective_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    production_restart_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    production_validation_status: Mapped[ProductionValidationStatus] = mapped_column(
        Enum(ProductionValidationStatus, name="production_validation_status", native_enum=False, create_constraint=True, validate_strings=True),
        nullable=False,
        default=ProductionValidationStatus.NOT_READY,
        server_default=ProductionValidationStatus.NOT_READY.value,
        index=True,
    )
    production_validation_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_resolution_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    category: Mapped["Category"] = relationship(back_populates="tickets")
    requester: Mapped["User"] = relationship(
        back_populates="requested_tickets",
        foreign_keys=[requester_id],
    )
    assignee: Mapped["User | None"] = relationship(
        back_populates="assigned_tickets",
        foreign_keys=[assigned_to],
    )
    production_line: Mapped["ProductionLine | None"] = relationship(
        back_populates="tickets"
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="ticket",
        passive_deletes=True,
    )
    comments: Mapped[list["Comment"]] = relationship(
        back_populates="ticket",
        passive_deletes=True,
    )
    history_entries: Mapped[list["TicketHistory"]] = relationship(
        back_populates="ticket",
        passive_deletes=True,
    )
    validations: Mapped[list["TicketValidation"]] = relationship(
        back_populates="ticket",
        passive_deletes=True,
    )

    @property
    def missing_declaration_fields(self) -> list[str]:
        has_dmc_data = any([
            self.incident_start_datetime is not None,
            bool((self.machine_id or "").strip()),
            bool((self.mold_id or "").strip()),
            bool(self.references_to_declare),
        ])
        if not has_dmc_data:
            return []
        missing: list[str] = []
        if self.incident_start_datetime is None:
            missing.append("incident_start_datetime")
        if not (self.machine_id or "").strip():
            missing.append("machine_id")
        if not (self.mold_id or "").strip():
            missing.append("mold_id")
        refs = self.references_to_declare or []
        if not any(str(r).strip() for r in refs):
            missing.append("references_to_declare")
        if not (self.description or "").strip():
            missing.append("description")
        return missing
