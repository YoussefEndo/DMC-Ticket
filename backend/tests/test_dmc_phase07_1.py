from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import Role
from tests.ticket_helpers import csrf_headers, login_user


def _dmc_payload(**overrides):
    payload = {
        "description": "Non-déclaration constatée sur la machine.",
        "incident_start_datetime": datetime(2026, 12, 16, 8, 30, tzinfo=UTC).isoformat(),
        "machine_id": " 1301t ",
        "mold_id": " 5917 ",
        "references_to_declare": [" 409350203NTN ", "409350203NTN", " ABC123 "],
        "error_message": "  Err 42  ",
    }
    payload.update(overrides)
    return payload


def test_create_dmc_declaration_normalizes_and_dedupes(api_client: TestClient, db_session: Session) -> None:
    login_user(db_session, api_client, role=Role.DEMANDEUR)

    r = api_client.post("/api/v1/tickets", json=_dmc_payload(), headers=csrf_headers(api_client))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["machine_id"] == "1301T"
    assert body["mold_id"] == "5917"
    assert body["references_to_declare"] == ["409350203NTN", "ABC123"]
    assert body["error_message"] == "Err 42"
    assert body["incident_type"] is None
    for legacy_field in (
        "title",
        "category",
        "production_line",
        "declaration_completeness",
        "missing_declaration_fields",
        "source",
        "uap",
        "email_subject",
    ):
        assert legacy_field not in body


def test_create_dmc_declaration_requires_fields(api_client: TestClient, db_session: Session) -> None:
    login_user(db_session, api_client, role=Role.DEMANDEUR)

    payload = _dmc_payload()
    payload.pop("machine_id")
    r = api_client.post("/api/v1/tickets", json=payload, headers=csrf_headers(api_client))
    assert r.status_code == 422


def test_create_rejects_empty_references(api_client: TestClient, db_session: Session) -> None:
    login_user(db_session, api_client, role=Role.DEMANDEUR)

    payload = _dmc_payload(references_to_declare=[" ", ""])
    r = api_client.post("/api/v1/tickets", json=payload, headers=csrf_headers(api_client))
    assert r.status_code in (400, 422)


def test_legacy_payload_fields_are_rejected(api_client: TestClient, db_session: Session) -> None:
    login_user(db_session, api_client, role=Role.DEMANDEUR)
    r = api_client.post(
        "/api/v1/tickets",
        json=_dmc_payload(title="Legacy", category_id="00000000-0000-0000-0000-000000000001"),
        headers=csrf_headers(api_client),
    )
    assert r.status_code == 422


def test_partial_update_recalculates_declaration_and_records_history(api_client: TestClient, db_session: Session) -> None:
    login_user(db_session, api_client, role=Role.DEMANDEUR)
    created = api_client.post("/api/v1/tickets", json=_dmc_payload(), headers=csrf_headers(api_client)).json()
    ticket_id = created["id"]

    r = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"machine_id": " 2200t ", "description": "Description mise à jour"},
        headers=csrf_headers(api_client),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["machine_id"] == "2200T"
    assert body["description"] == "Description mise à jour"
    assert "declaration_completeness" not in body

    # Mandatory declaration fields can no longer be nulled.
    for field in (
        "incident_start_datetime",
        "machine_id",
        "mold_id",
        "references_to_declare",
        "description",
    ):
        rejected = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={field: None},
            headers=csrf_headers(api_client),
        )
        assert rejected.status_code == 422, (field, rejected.text)

    hist = api_client.get(f"/api/v1/tickets/{ticket_id}/history")
    assert hist.status_code == 200
    actions = [h["action"] for h in hist.json()]
    assert "TICKET_UPDATED" in actions


def test_requester_cannot_update_email_metadata(api_client: TestClient, db_session: Session) -> None:
    login_user(db_session, api_client, role=Role.DEMANDEUR)
    created = api_client.post("/api/v1/tickets", json=_dmc_payload(), headers=csrf_headers(api_client)).json()
    ticket_id = created["id"]

    r = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"email_subject": "injected"},
        headers=csrf_headers(api_client),
    )
    assert r.status_code == 422
