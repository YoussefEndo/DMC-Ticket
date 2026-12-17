import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Role,
    Ticket,
    TicketHistory,
    TicketStatus,
    TicketValidation,
    ValidationStatus,
)
from tests.attachment_helpers import image_bytes, upload_attachment
from tests.auth_helpers import LOCAL_PASSWORD, login, make_local_user
from tests.factories import make_attachment, make_category, make_ticket
from tests.ticket_helpers import csrf_headers, login_user

REMOVED_TICKET_FIELDS = (
    "root_cause",
    "corrective_action",
    "production_restart_confirmed_at",
    "production_validation_status",
    "production_validation_comment",
    "final_resolution_confirmed_at",
)
REMOVED_DASHBOARD_KEYS = (
    "awaiting_production_validation",
    "production_validation_failed",
)


def _dmc_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "description": "Non-déclaration constatée sur la machine.",
        "incident_start_datetime": datetime(
            2026, 12, 16, 8, 30, tzinfo=UTC
        ).isoformat(),
        "machine_id": "1301T",
        "mold_id": "5917",
        "references_to_declare": ["409350203NTN"],
    }
    payload.update(overrides)
    return payload


def _history_entries(db_session: Session, ticket_id: object) -> list[TicketHistory]:
    db_session.expire_all()
    return list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(str(ticket_id)))
            .order_by(TicketHistory.created_at.asc(), TicketHistory.id.asc())
        ).scalars()
    )


def _close_ticket(api_client: TestClient, ticket_id: object):
    return api_client.patch(
        f"/api/v1/tickets/{ticket_id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )


def test_simplified_workflow_full_path_records_ticket_closed_event(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(
        db_session,
        api_client,
        role=Role.DEMANDEUR,
        username="demandeur07",
        email="d07@example.com",
    )
    created = api_client.post(
        "/api/v1/tickets",
        json=_dmc_payload(),
        headers=csrf_headers(api_client),
    )
    assert created.status_code == 201, created.text
    created_body = created.json()
    assert created_body["status"] == "NOUVEAU"
    for field in REMOVED_TICKET_FIELDS:
        assert field not in created_body
    ticket_id = created_body["id"]

    admin = login_user(
        db_session,
        api_client,
        role=Role.ADMINISTRATEUR,
        username="admin07",
        email="a07@example.com",
    )
    assignment = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"assigned_to": str(admin.id)},
        headers=csrf_headers(api_client),
    )
    assert assignment.status_code == 200, assignment.text
    assert assignment.json()["assignee"]["id"] == str(admin.id)

    dmc_update = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={
            "machine_id": " 2200t ",
            "description": "Description complétée en cours.",
        },
        headers=csrf_headers(api_client),
    )
    assert dmc_update.status_code == 200, dmc_update.text
    assert dmc_update.json()["machine_id"] == "2200T"

    for target in ("EN_COURS", "EN_ATTENTE_VALIDATION"):
        transition = api_client.patch(
            f"/api/v1/tickets/{ticket_id}/status",
            json={"status": target},
            headers=csrf_headers(api_client),
        )
        assert transition.status_code == 200, transition.text
        assert transition.json()["status"] == target

    assert (
        login(
            api_client,
            username="demandeur07",
            password=LOCAL_PASSWORD,
        ).status_code
        == 200
    )
    uploaded = upload_attachment(
        api_client,
        ticket_id,
        image_bytes("PNG"),
        filename="preuve-intervention.png",
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment_id = uploaded.json()["id"]
    requester_detail = api_client.get(f"/api/v1/tickets/{ticket_id}")
    assert requester_detail.status_code == 200
    detail_body = requester_detail.json()
    assert detail_body["status"] == "EN_ATTENTE_VALIDATION"
    assert len(detail_body["attachments"]) == 1
    assert detail_body["attachments"][0]["id"] == attachment_id
    assert detail_body["attachments"][0]["validation"] is None

    assert (
        login(
            api_client,
            username="admin07",
            password=LOCAL_PASSWORD,
        ).status_code
        == 200
    )
    approved = api_client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/{attachment_id}/validate",
        json={"comment": "Intervention conforme"},
        headers=csrf_headers(api_client),
    )
    assert approved.status_code == 201, approved.text
    assert approved.json()["status"] == "APPROVED"

    closed = _close_ticket(api_client, ticket_id)
    assert closed.status_code == 200, closed.text
    closed_body = closed.json()
    assert closed_body["status"] == "CLOTURE"
    for field in REMOVED_TICKET_FIELDS:
        assert field not in closed_body

    db_session.expire_all()
    ticket = db_session.get(Ticket, UUID(ticket_id))
    assert ticket is not None
    assert ticket.status is TicketStatus.CLOTURE
    assert ticket.final_resolution_confirmed_at is None
    assert ticket.production_validation_status is not None

    entries = _history_entries(db_session, ticket_id)
    actions = [entry.action for entry in entries]
    assert actions == [
        "TICKET_CREATED",
        "ASSIGNMENT_CHANGED",
        "TICKET_UPDATED",
        "STATUS_CHANGED",
        "STATUS_CHANGED",
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_VALIDATED",
        "STATUS_CHANGED",
        "TICKET_CLOSED",
    ]
    status_entry, closed_entry = entries[-2:]
    assert (status_entry.old_value, status_entry.new_value) == (
        "EN_ATTENTE_VALIDATION",
        "CLOTURE",
    )
    assert closed_entry.old_value is None
    assert closed_entry.user_id == admin.id
    assert json.loads(closed_entry.new_value) == {
        "approved_attachment_ids": [attachment_id],
        "approved_screenshot_count": 1,
        "status": "CLOTURE",
    }
    assert requester.id != admin.id


def _make_awaiting_ticket(
    db_session: Session,
    *,
    category: object,
    requester: object,
    title: str,
) -> Ticket:
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title=title,
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    db_session.flush()
    return ticket


def _add_capture(
    db_session: Session,
    *,
    ticket: Ticket,
    requester: object,
    admin: object,
    decision: ValidationStatus | None,
    comment: str | None = None,
) -> object:
    suffix = uuid4().hex
    attachment = make_attachment(
        db_session,
        ticket=ticket,
        uploader=requester,
        file_name=f"capture-{suffix}.png",
        stored_name=f"capture-{suffix}.png",
    )
    db_session.flush()
    if decision is not None:
        db_session.add(
            TicketValidation(
                ticket_id=ticket.id,
                attachment_id=attachment.id,
                validated_by=admin.id,
                status=decision,
                comment=comment,
                validated_at=datetime.now(UTC),
            )
        )
        db_session.flush()
    return attachment


def test_closure_rules_require_approved_capture_and_no_pending_capture(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(
        db_session,
        username="demandeur07",
        email="d07@example.com",
    )
    admin = login_user(
        db_session,
        api_client,
        role=Role.ADMINISTRATEUR,
        username="admin07",
        email="a07@example.com",
    )

    # 1. No screenshot at all -> 422.
    empty = _make_awaiting_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Sans capture",
    )
    response = _close_ticket(api_client, empty.id)
    assert response.status_code == 422, response.text
    assert "approuvée" in response.json()["detail"].lower()
    db_session.expire_all()
    assert db_session.get(Ticket, empty.id).status is TicketStatus.EN_ATTENTE_VALIDATION
    assert _history_entries(db_session, empty.id) == []

    # 2. A pending screenshot blocks closure -> 422.
    pending_ticket = _make_awaiting_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Capture en attente",
    )
    _add_capture(
        db_session,
        ticket=pending_ticket,
        requester=requester,
        admin=admin,
        decision=None,
    )
    response = _close_ticket(api_client, pending_ticket.id)
    assert response.status_code == 422, response.text
    assert "examinées" in response.json()["detail"].lower()
    db_session.expire_all()
    assert (
        db_session.get(Ticket, pending_ticket.id).status
        is TicketStatus.EN_ATTENTE_VALIDATION
    )
    assert _history_entries(db_session, pending_ticket.id) == []

    # 3. Only rejected screenshots -> 422.
    rejected_ticket = _make_awaiting_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Capture rejetée",
    )
    _add_capture(
        db_session,
        ticket=rejected_ticket,
        requester=requester,
        admin=admin,
        decision=ValidationStatus.REJECTED,
        comment="Capture floue",
    )
    response = _close_ticket(api_client, rejected_ticket.id)
    assert response.status_code == 422, response.text
    assert "approuvée" in response.json()["detail"].lower()
    assert "rejetées" in response.json()["detail"].lower()
    db_session.expire_all()
    assert (
        db_session.get(Ticket, rejected_ticket.id).status
        is TicketStatus.EN_ATTENTE_VALIDATION
    )
    assert _history_entries(db_session, rejected_ticket.id) == []

    # 4. One approved + one rejected + zero pending -> allowed.
    mixed_ticket = _make_awaiting_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Une approuvée et une rejetée",
    )
    approved_mixed = _add_capture(
        db_session,
        ticket=mixed_ticket,
        requester=requester,
        admin=admin,
        decision=ValidationStatus.APPROVED,
        comment="Conforme",
    )
    _add_capture(
        db_session,
        ticket=mixed_ticket,
        requester=requester,
        admin=admin,
        decision=ValidationStatus.REJECTED,
        comment="Capture floue",
    )
    response = _close_ticket(api_client, mixed_ticket.id)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CLOTURE"
    db_session.expire_all()
    assert db_session.get(Ticket, mixed_ticket.id).status is TicketStatus.CLOTURE
    mixed_entries = _history_entries(db_session, mixed_ticket.id)
    assert [entry.action for entry in mixed_entries] == [
        "STATUS_CHANGED",
        "TICKET_CLOSED",
    ]
    assert json.loads(mixed_entries[-1].new_value) == {
        "approved_attachment_ids": [str(approved_mixed.id)],
        "approved_screenshot_count": 1,
        "status": "CLOTURE",
    }

    # 5. One approved + one pending -> refused with 422.
    partially_pending = _make_awaiting_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Une approuvée et une en attente",
    )
    _add_capture(
        db_session,
        ticket=partially_pending,
        requester=requester,
        admin=admin,
        decision=ValidationStatus.APPROVED,
        comment="Conforme",
    )
    _add_capture(
        db_session,
        ticket=partially_pending,
        requester=requester,
        admin=admin,
        decision=None,
    )
    response = _close_ticket(api_client, partially_pending.id)
    assert response.status_code == 422, response.text
    assert "examinées" in response.json()["detail"].lower()
    db_session.expire_all()
    assert (
        db_session.get(Ticket, partially_pending.id).status
        is TicketStatus.EN_ATTENTE_VALIDATION
    )
    assert _history_entries(db_session, partially_pending.id) == []

    # 6. Multiple approved + zero pending -> allowed, all approved ids recorded.
    multiple_ticket = _make_awaiting_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Plusieurs approuvées",
    )
    first_approved = _add_capture(
        db_session,
        ticket=multiple_ticket,
        requester=requester,
        admin=admin,
        decision=ValidationStatus.APPROVED,
        comment="Conforme 1",
    )
    second_approved = _add_capture(
        db_session,
        ticket=multiple_ticket,
        requester=requester,
        admin=admin,
        decision=ValidationStatus.APPROVED,
        comment="Conforme 2",
    )
    response = _close_ticket(api_client, multiple_ticket.id)
    assert response.status_code == 200, response.text
    db_session.expire_all()
    entries = _history_entries(db_session, multiple_ticket.id)
    assert [entry.action for entry in entries] == [
        "STATUS_CHANGED",
        "TICKET_CLOSED",
    ]
    metadata = json.loads(entries[-1].new_value)
    assert metadata["approved_screenshot_count"] == 2
    assert set(metadata["approved_attachment_ids"]) == {
        str(first_approved.id),
        str(second_approved.id),
    }


def test_removed_production_endpoints_fields_and_filter_are_gone(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(
        db_session,
        api_client,
        role=Role.DEMANDEUR,
        username="demandeur07",
        email="d07@example.com",
    )
    created = api_client.post(
        "/api/v1/tickets",
        json=_dmc_payload(),
        headers=csrf_headers(api_client),
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]

    list_response = api_client.get("/api/v1/tickets")
    assert list_response.status_code == 200
    detail_response = api_client.get(f"/api/v1/tickets/{ticket_id}")
    assert detail_response.status_code == 200
    for payload in (
        created.json(),
        list_response.json()["items"][0],
        detail_response.json(),
    ):
        for field in REMOVED_TICKET_FIELDS:
            assert field not in payload

    admin = login_user(
        db_session,
        api_client,
        role=Role.ADMINISTRATEUR,
        username="admin07",
        email="a07@example.com",
    )

    for field, value in (
        ("root_cause", "Cause legacy"),
        ("corrective_action", "Action legacy"),
    ):
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={field: value},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (field, response.text)

    removed_endpoints = (
        ("post", f"/api/v1/tickets/{ticket_id}/investigation", {"root_cause": "x"}),
        ("patch", f"/api/v1/tickets/{ticket_id}/investigation", {"root_cause": "x"}),
        (
            "post",
            f"/api/v1/tickets/{ticket_id}/production-validation",
            {"outcome": "VALIDATED", "comment": "ok"},
        ),
        (
            "post",
            f"/api/v1/tickets/{ticket_id}/final-resolution",
            {"confirm": True},
        ),
    )
    for method, path, body in removed_endpoints:
        response = api_client.request(
            method,
            path,
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 404, (method, path, response.text)

    for endpoint in (
        "/api/v1/tickets",
        "/api/v1/tickets/dashboard-summary",
    ):
        response = api_client.get(
            endpoint,
            params={"production_validation_status": "AWAITING_PRODUCTION"},
        )
        assert response.status_code == 422, (endpoint, response.text)
        assert "production_validation_status" in response.json()["detail"]

    summary = api_client.get("/api/v1/tickets/dashboard-summary")
    assert summary.status_code == 200
    summary_body = summary.json()
    for key in REMOVED_DASHBOARD_KEYS:
        assert key not in summary_body
    assert "EN_ATTENTE_VALIDATION" in {
        row["status"] for row in summary_body["by_status"]
    }

    valid_update = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"assigned_to": str(admin.id)},
        headers=csrf_headers(api_client),
    )
    assert valid_update.status_code == 200, valid_update.text
    for field in REMOVED_TICKET_FIELDS:
        assert field not in valid_update.json()
    assert requester.id != admin.id


def test_rejected_capture_reason_is_visible_and_previous_capture_is_preserved(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    requester = make_local_user(
        db_session,
        username="demandeur07",
        email="d07@example.com",
    )
    admin = make_local_user(
        db_session,
        username="admin07",
        email="a07@example.com",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Capture rejetée puis remplacée",
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    db_session.flush()

    assert (
        login(
            api_client,
            username="demandeur07",
            password=LOCAL_PASSWORD,
        ).status_code
        == 200
    )
    first = upload_attachment(
        api_client,
        ticket.id,
        image_bytes("PNG"),
        filename="premiere.png",
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]

    assert (
        login(api_client, username="admin07", password=LOCAL_PASSWORD).status_code
        == 200
    )
    rejected = api_client.post(
        f"/api/v1/tickets/{ticket.id}/attachments/{first_id}/reject",
        json={"comment": "Capture floue"},
        headers=csrf_headers(api_client),
    )
    assert rejected.status_code == 201, rejected.text

    assert (
        login(
            api_client,
            username="demandeur07",
            password=LOCAL_PASSWORD,
        ).status_code
        == 200
    )
    detail = api_client.get(f"/api/v1/tickets/{ticket.id}")
    assert detail.status_code == 200
    assert len(detail.json()["attachments"]) == 1
    first_read = detail.json()["attachments"][0]
    assert first_read["id"] == first_id
    assert first_read["validation"]["status"] == "REJECTED"
    assert first_read["validation"]["comment"] == "Capture floue"

    replacement = upload_attachment(
        api_client,
        ticket.id,
        image_bytes("PNG"),
        filename="remplacement.png",
    )
    assert replacement.status_code == 201, replacement.text
    replacement_id = replacement.json()["id"]
    detail_after = api_client.get(f"/api/v1/tickets/{ticket.id}")
    assert detail_after.status_code == 200
    attachments = detail_after.json()["attachments"]
    assert [item["id"] for item in attachments] == [first_id, replacement_id]
    assert attachments[0]["validation"]["status"] == "REJECTED"
    assert attachments[0]["validation"]["comment"] == "Capture floue"
    assert attachments[1]["validation"] is None

    history = api_client.get(f"/api/v1/tickets/{ticket.id}/history")
    assert history.status_code == 200
    assert [entry["action"] for entry in history.json()] == [
        "ATTACHMENT_UPLOADED",
        "ATTACHMENT_REJECTED",
        "ATTACHMENT_UPLOADED",
    ]
    assert admin.id != requester.id
