from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, Ticket
from app.models.enums import DeclarationCompleteness, TicketSource, TicketStatus
from tests.ticket_helpers import csrf_headers, login_user

LEGACY_FIELDS = (
    "title",
    "category",
    "production_line",
    "mold_reference",
    "problem_date",
    "uap",
    "source",
    "declaration_completeness",
    "missing_declaration_fields",
    "email_subject",
    "email_sender",
    "email_received_at",
    "email_message_id",
    "email_body",
)


def _six_field_payload(**overrides: object) -> dict[str, object]:
    incident_start = (datetime.now(UTC) - timedelta(hours=2)).replace(microsecond=0)
    payload: dict[str, object] = {
        "incident_start_datetime": incident_start.isoformat(),
        "machine_id": " 1301t ",
        "mold_id": " 5917 ",
        "references_to_declare": [" 409350203NTN ", "409350203NTN", " ABC123 "],
        "description": "Déclaration erronée constatée sur la machine.",
    }
    payload.update(overrides)
    return payload


def test_requester_submits_only_six_fields_with_server_derived_internals(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    before = datetime.now(UTC)
    response = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(),
        headers=csrf_headers(api_client),
    )
    after = datetime.now(UTC)

    assert response.status_code == 201, response.text
    body = response.json()

    # The six submitted fields are mapped and normalized.
    assert body["machine_id"] == "1301T"
    assert body["mold_id"] == "5917"
    assert body["references_to_declare"] == ["409350203NTN", "ABC123"]
    assert body["description"] == "Déclaration erronée constatée sur la machine."
    assert body["error_message"] is None
    assert body["incident_type"] is None
    incident_start = datetime.fromisoformat(body["incident_start_datetime"])
    assert incident_start.tzinfo is not None

    # Internal fields are derived server-side and never exposed by the API.
    assert body["ticket_number"] == "DMC-000001"
    for legacy_field in LEGACY_FIELDS:
        assert legacy_field not in body, legacy_field

    # Creation timestamp is recorded automatically and distinct from the incident start.
    created_at = datetime.fromisoformat(body["created_at"])
    assert before - timedelta(seconds=5) <= created_at <= after + timedelta(seconds=5)
    assert created_at != incident_start

    # Detail endpoint returns all six submitted fields.
    detail = api_client.get(f"/api/v1/tickets/{body['id']}")
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["incident_start_datetime"] == body["incident_start_datetime"]
    assert detail_body["machine_id"] == "1301T"
    assert detail_body["mold_id"] == "5917"
    assert detail_body["references_to_declare"] == ["409350203NTN", "ABC123"]
    assert detail_body["description"] == body["description"]
    assert detail_body["error_message"] is None
    assert detail_body["created_at"] == body["created_at"]
    for legacy_field in LEGACY_FIELDS:
        assert legacy_field not in detail_body, legacy_field

    # Default internal category and derived values are persisted for DB compatibility.
    db_session.expire_all()
    categories = db_session.execute(
        select(Category).where(Category.name == "Déclaration d'incident DMC")
    ).scalars().all()
    assert len(categories) == 1
    ticket = db_session.execute(select(Ticket)).scalar_one()
    assert ticket.category_id == categories[0].id
    assert ticket.title == "Déclaration DMC UAP1 – 1301T – 5917"
    assert ticket.uap == "UAP1"
    assert ticket.source is TicketSource.APPLICATION
    assert ticket.status is TicketStatus.NOUVEAU
    assert ticket.declaration_completeness is DeclarationCompleteness.COMPLETE
    assert ticket.created_at is not None
    assert ticket.incident_start_datetime is not None


def test_optional_error_message_is_stored_or_normalized_to_none(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    with_error = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(error_message="  Erreur DMC 42  "),
        headers=csrf_headers(api_client),
    )
    assert with_error.status_code == 201, with_error.text
    assert with_error.json()["error_message"] == "Erreur DMC 42"

    blank_error = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(error_message="   "),
        headers=csrf_headers(api_client),
    )
    assert blank_error.status_code == 201, blank_error.text
    assert blank_error.json()["error_message"] is None

    null_error = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(error_message=None),
        headers=csrf_headers(api_client),
    )
    assert null_error.status_code == 201, null_error.text
    assert null_error.json()["error_message"] is None


def test_missing_mandatory_declaration_fields_are_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    for field in (
        "incident_start_datetime",
        "machine_id",
        "mold_id",
        "references_to_declare",
        "description",
    ):
        payload = _six_field_payload()
        payload.pop(field)
        response = api_client.post(
            "/api/v1/tickets",
            json=payload,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (field, response.text)

    blank_values = {
        "incident_start_datetime": None,
        "machine_id": "   ",
        "mold_id": "",
        "references_to_declare": ["  ", ""],
        "description": "   ",
    }
    for field, value in blank_values.items():
        payload = _six_field_payload()
        payload[field] = value
        response = api_client.post(
            "/api/v1/tickets",
            json=payload,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (field, response.text)

    db_session.expire_all()
    assert db_session.execute(select(Ticket)).scalars().all() == []


def test_legacy_payload_fields_are_rejected_on_create(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    legacy_fields = {
        "title": "Titre legacy",
        "category_id": "00000000-0000-0000-0000-000000000001",
        "production_line_id": "00000000-0000-0000-0000-000000000002",
        "mold_reference": "M-204",
        "problem_date": "2026-12-10",
        "uap": "UAP1",
        "source": "EMAIL",
        "declaration_completeness": "COMPLETE",
        "email_subject": "Sujet",
        "email_sender": "sender@example.com",
        "email_body": "Corps",
    }
    for field, value in legacy_fields.items():
        response = api_client.post(
            "/api/v1/tickets",
            json=_six_field_payload(**{field: value}),
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (field, response.text)

    db_session.expire_all()
    assert db_session.execute(select(Ticket)).scalars().all() == []


def test_invalid_or_future_incident_datetime_is_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    response = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(incident_start_datetime=future),
        headers=csrf_headers(api_client),
    )
    assert response.status_code == 422, response.text

    response = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(incident_start_datetime="not-a-datetime"),
        headers=csrf_headers(api_client),
    )
    assert response.status_code == 422, response.text

    db_session.expire_all()
    assert db_session.execute(select(Ticket)).scalars().all() == []


def test_incident_type_is_stored_at_creation_and_invalid_values_are_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)
    created = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(incident_type="MISSING_DECLARATION"),
        headers=csrf_headers(api_client),
    )
    assert created.status_code == 201, created.text
    assert created.json()["incident_type"] == "MISSING_DECLARATION"

    new_mold = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(incident_type="NEW_MOLD_VALIDATION"),
        headers=csrf_headers(api_client),
    )
    assert new_mold.status_code == 201, new_mold.text
    assert new_mold.json()["incident_type"] == "NEW_MOLD_VALIDATION"

    invalid = api_client.post(
        "/api/v1/tickets",
        json=_six_field_payload(incident_type="INCONNU"),
        headers=csrf_headers(api_client),
    )
    assert invalid.status_code == 422
