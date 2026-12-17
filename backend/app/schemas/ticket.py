from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from app.models.enums import (
    IncidentType,
    Role,
    TicketStatus,
    ValidationStatus,
)

DESCRIPTION_MAX_LENGTH = 20_000
COMMENT_MAX_LENGTH = 5_000
VALIDATION_COMMENT_MAX_LENGTH = 2_000
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

DescriptionStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=DESCRIPTION_MAX_LENGTH,
    ),
]
MachineIdStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
]
MoldIdStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
]
ReferenceStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]
CommentStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=COMMENT_MAX_LENGTH,
    ),
]
ValidationCommentStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=VALIDATION_COMMENT_MAX_LENGTH,
    ),
]

SortField = Literal[
    "created_at",
    "updated_at",
    "ticket_number",
    "status",
]
SortOrder = Literal["asc", "desc"]


def _normalize_incident_start(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    normalized = (
        value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    )
    if normalized > datetime.now(UTC) + timedelta(seconds=60):
        raise ValueError(
            "La date/heure de début de l'anomalie ne peut pas être dans le futur."
        )
    return normalized


def _normalize_references(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        v = item.strip()
        if not v:
            continue
        key = v.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(v)
    if not cleaned:
        raise ValueError("Au moins une référence valide est obligatoire.")
    return cleaned


def _normalize_machine_mold(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip().upper() or None


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


class TicketCreate(BaseModel):
    """Six-field UAP1 DMC incident declaration submitted by the Demandeur."""

    model_config = ConfigDict(extra="forbid")

    incident_start_datetime: datetime
    machine_id: MachineIdStr
    mold_id: MoldIdStr
    references_to_declare: list[ReferenceStr]
    description: DescriptionStr
    error_message: str | None = None
    incident_type: IncidentType | None = None

    @field_validator("references_to_declare", mode="after")
    @classmethod
    def normalize_references(cls, value: list[str]) -> list[str]:
        cleaned = _normalize_references(value)
        assert cleaned is not None
        return cleaned

    @field_validator("machine_id", "mold_id", mode="after")
    @classmethod
    def normalize_machine_mold(cls, value: str) -> str:
        cleaned = _normalize_machine_mold(value)
        assert cleaned is not None
        return cleaned

    @field_validator("incident_start_datetime", mode="after")
    @classmethod
    def normalize_incident_start(cls, value: datetime) -> datetime:
        normalized = _normalize_incident_start(value)
        assert normalized is not None
        return normalized

    @field_validator("error_message", mode="after")
    @classmethod
    def normalize_error_message(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class _TicketUpdateBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: DescriptionStr | None = None
    incident_start_datetime: datetime | None = None
    machine_id: MachineIdStr | None = None
    mold_id: MoldIdStr | None = None
    references_to_declare: list[ReferenceStr] | None = None
    error_message: str | None = None

    @field_validator(
        "description",
        "incident_start_datetime",
        "machine_id",
        "mold_id",
        "references_to_declare",
        mode="after",
    )
    @classmethod
    def reject_null_for_required_fields(
        cls, value: object, info: ValidationInfo
    ) -> object:
        if value is None:
            raise ValueError(f"Le champ {info.field_name} ne peut pas être nul.")
        return value

    @field_validator("references_to_declare", mode="after")
    @classmethod
    def normalize_references_update(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_references(value)

    @field_validator("machine_id", "mold_id", mode="after")
    @classmethod
    def normalize_machine_mold_update(cls, value: str | None) -> str | None:
        return _normalize_machine_mold(value)

    @field_validator("incident_start_datetime", mode="after")
    @classmethod
    def normalize_incident_start(cls, value: datetime | None) -> datetime | None:
        return _normalize_incident_start(value)

    @field_validator("error_message", mode="after")
    @classmethod
    def normalize_error_message(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class TicketUpdateRequester(_TicketUpdateBase):
    pass


class TicketUpdateAdmin(_TicketUpdateBase):
    assigned_to: UUID | None = None
    incident_type: IncidentType | None = None


class TicketStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TicketStatus


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: CommentStr
    is_internal: bool = False


class AttachmentValidationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: ValidationCommentStr | None = None

    @field_validator("comment", mode="after")
    @classmethod
    def empty_comment_is_none(cls, value: str | None) -> str | None:
        return value or None


class AttachmentRejectionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: ValidationCommentStr


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str
    role: Role


class AttachmentValidationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    attachment_id: UUID
    status: ValidationStatus
    comment: str | None = None
    validated_at: datetime | None = None
    validator: UserSummary
    created_at: datetime


class AttachmentValidationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: ValidationStatus
    comment: str | None = None
    validated_at: datetime | None = None


class AttachmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    file_name: str
    mime_type: str
    file_size: int
    attachment_type: str
    uploader: UserSummary
    created_at: datetime
    validation: AttachmentValidationSummary | None = None


class AttachmentListResponse(BaseModel):
    items: list[AttachmentRead]
    total: int


class AttachmentValidationListResponse(BaseModel):
    items: list[AttachmentValidationRead]
    total: int


class CommentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    content: str
    is_internal: bool
    user: UserSummary
    created_at: datetime


class TicketHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_id: UUID
    action: str
    old_value: str | None = None
    new_value: str | None = None
    user: UserSummary
    created_at: datetime


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticket_number: str
    description: str
    status: TicketStatus
    requester: UserSummary
    assignee: UserSummary | None = None
    created_at: datetime
    updated_at: datetime

    # Six-field UAP1 DMC incident declaration
    incident_start_datetime: datetime | None = None
    machine_id: str | None = None
    mold_id: str | None = None
    references_to_declare: list[str] | None = None
    error_message: str | None = None
    incident_type: IncidentType | None = None


class TicketDetailRead(TicketRead):
    attachments: list[AttachmentRead] = Field(default_factory=list)
    comments: list[CommentRead] = Field(default_factory=list)


class TicketListResponse(BaseModel):
    items: list[TicketRead]
    total: int
    page: int
    page_size: int
    total_pages: int
