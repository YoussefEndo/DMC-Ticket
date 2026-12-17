from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import CSRF_HEADER_NAME
from app.models import Comment, Role, Ticket, TicketHistory, TicketStatus
from app.schemas.ticket import TicketUpdateRequester
from app.services.ticket_service import TicketService, TicketValidationError
from tests.auth_helpers import LOCAL_PASSWORD, login, logout
from tests.factories import (
    make_attachment,
    make_category,
    make_production_line,
    make_ticket,
    make_user,
)
from tests.ticket_helpers import (
    create_ticket,
    csrf_headers,
    login_user,
    make_ticket_payload,
)


def _assert_csrf_rejected(response: Response) -> None:
    assert response.status_code == 403
    assert response.json()["detail"] == "Requête rejetée."


def test_all_ticket_mutations_require_valid_csrf(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    requester_ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Ticket CSRF demandeur",
    )
    admin_ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Ticket CSRF admin",
    )
    db_session.flush()
    requester_ticket_id = str(requester_ticket.id)
    admin_ticket_id = str(admin_ticket.id)

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    for headers in ({}, {CSRF_HEADER_NAME: "invalid-token"}):
        _assert_csrf_rejected(
            api_client.post(
                "/api/v1/tickets",
                json=make_ticket_payload(),
                headers=headers,
            )
        )
        _assert_csrf_rejected(
            api_client.patch(
                f"/api/v1/tickets/{requester_ticket_id}",
                json={"description": "Mutation CSRF"},
                headers=headers,
            )
        )
        _assert_csrf_rejected(
            api_client.post(
                f"/api/v1/tickets/{requester_ticket_id}/cancel",
                headers=headers,
            )
        )
        _assert_csrf_rejected(
            api_client.post(
                f"/api/v1/tickets/{requester_ticket_id}/comments",
                json={"content": "Commentaire CSRF"},
                headers=headers,
            )
        )

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    for headers in ({}, {CSRF_HEADER_NAME: "invalid-token"}):
        _assert_csrf_rejected(
            api_client.patch(
                f"/api/v1/tickets/{admin_ticket_id}/status",
                json={"status": "EN_COURS"},
                headers=headers,
            )
        )

    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(Ticket)).scalar_one() == 2
    assert db_session.execute(select(func.count()).select_from(Comment)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count()).select_from(TicketHistory)
        ).scalar_one()
        == 0
    )
    refreshed_requester = db_session.get(Ticket, requester_ticket.id)
    refreshed_admin = db_session.get(Ticket, admin_ticket.id)
    assert refreshed_requester is not None
    assert refreshed_requester.title == "Ticket CSRF demandeur"
    assert refreshed_requester.status is TicketStatus.NOUVEAU
    assert refreshed_admin is not None
    assert refreshed_admin.title == "Ticket CSRF admin"
    assert refreshed_admin.status is TicketStatus.NOUVEAU


def test_logout_revokes_ticket_api_access(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)
    created = create_ticket(api_client)
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    assert api_client.get("/api/v1/tickets").status_code == 200
    assert api_client.get(f"/api/v1/tickets/{ticket_id}").status_code == 200

    assert logout(api_client).status_code == 204

    assert api_client.get("/api/v1/tickets").status_code == 401
    assert api_client.get(f"/api/v1/tickets/{ticket_id}").status_code == 401
    assert (
        api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={"description": "Après déconnexion"},
            headers=csrf_headers(api_client),
        ).status_code
        == 401
    )


def test_ticket_field_length_boundaries_and_malformed_identifiers(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)
    created = create_ticket(
        api_client,
        machine_id="M" * 50,
        mold_id="O" * 50,
        references_to_declare=["r" * 120],
        description="d" * 20_000,
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]

    for overrides in (
        {"machine_id": "m" * 51},
        {"mold_id": "o" * 51},
        {"references_to_declare": ["r" * 121]},
        {"description": "d" * 20_001},
        {"title": "x" * 256},
        {"mold_reference": "m" * 121},
    ):
        payload = make_ticket_payload(**overrides)
        response = api_client.post(
            "/api/v1/tickets",
            json=payload,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (overrides, response.text)

    for body in (
        {"machine_id": "m" * 51},
        {"mold_id": "o" * 51},
        {"references_to_declare": ["r" * 121]},
        {"description": "d" * 20_001},
        {"title": "x" * 256},
        {"mold_reference": "m" * 121},
    ):
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (body, response.text)

    max_comment = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "c" * 5_000},
        headers=csrf_headers(api_client),
    )
    assert max_comment.status_code == 201, max_comment.text
    too_long_comment = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "c" * 5_001},
        headers=csrf_headers(api_client),
    )
    assert too_long_comment.status_code == 422

    for path in (
        "/api/v1/tickets/not-a-uuid",
        "/api/v1/tickets/not-a-uuid/comments",
        "/api/v1/tickets/not-a-uuid/history",
    ):
        assert api_client.get(path).status_code == 422


def test_mass_assignment_is_rejected_on_all_ticket_resources(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    ticket_id = str(ticket.id)

    malicious_create = make_ticket_payload()
    malicious_create.update(
        {
            "status": "CLOTURE",
            "requester_id": str(uuid4()),
            "ticket_number": "DMC-999999",
            "assigned_to": str(uuid4()),
            "password_hash": "forged",
        }
    )
    assert (
        api_client.post(
            "/api/v1/tickets",
            json=malicious_create,
            headers=csrf_headers(api_client),
        ).status_code
        == 422
    )

    for field, value in (
        ("requester_id", str(uuid4())),
        ("status", "CLOTURE"),
        ("assigned_to", str(uuid4())),
        ("id", str(uuid4())),
        ("ticket_number", "DMC-000999"),
    ):
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={field: value},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (field, response.text)

    for body in (
        {"content": "Commentaire", "user_id": str(uuid4())},
        {"content": "Commentaire", "id": str(uuid4())},
        {"content": "Commentaire", "ticket_id": str(uuid4())},
    ):
        response = api_client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422

    login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    for field, value in (
        ("requester_id", str(uuid4())),
        ("status", "EN_COURS"),
        ("id", str(uuid4())),
        ("ticket_number", "DMC-000999"),
    ):
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={field: value},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (field, response.text)

    db_session.expire_all()
    refreshed = db_session.get(Ticket, ticket.id)
    assert refreshed is not None
    assert refreshed.requester_id == requester.id
    assert refreshed.status is TicketStatus.NOUVEAU
    assert refreshed.title == "Ticket de test"
    assert refreshed.ticket_number != "DMC-999999"
    assert (
        db_session.execute(
            select(func.count())
            .select_from(TicketHistory)
            .where(TicketHistory.ticket_id == ticket.id)
        ).scalar_one()
        == 0
    )


def test_operations_roll_back_ticket_changes_when_history_commit_fails(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    owner = make_user(db_session)
    admin = make_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        full_name="Admin",
        role=Role.ADMINISTRATEUR,
    )
    status_ticket = make_ticket(
        db_session,
        category=category,
        requester=owner,
        title="Statut atomique",
        status=TicketStatus.NOUVEAU,
    )
    update_ticket = make_ticket(
        db_session,
        category=category,
        requester=owner,
        title="Titre atomique",
    )
    db_session.flush()
    db_session.commit()

    service = TicketService(db_session)

    def fail_commit() -> None:
        raise IntegrityError("simulated failure", {}, Exception("boom"))

    monkeypatch.setattr(service._repository, "commit", fail_commit)

    with pytest.raises(TicketValidationError):
        service.change_status(admin, status_ticket.id, TicketStatus.EN_COURS)

    db_session.expire_all()
    persisted_status = db_session.get(Ticket, status_ticket.id)
    assert persisted_status is not None
    assert persisted_status.status is TicketStatus.NOUVEAU

    with pytest.raises(TicketValidationError):
        service.update_ticket(
            admin,
            update_ticket.id,
            TicketUpdateRequester(description="Description non validée"),
        )

    db_session.expire_all()
    persisted_update = db_session.get(Ticket, update_ticket.id)
    assert persisted_update is not None
    assert persisted_update.title == "Titre atomique"
    assert persisted_update.description == "Description du ticket de test"
    assert (
        db_session.execute(
            select(func.count())
            .select_from(TicketHistory)
            .where(TicketHistory.ticket_id.in_([status_ticket.id, update_ticket.id]))
        ).scalar_one()
        == 0
    )


def test_ticket_list_and_detail_queries_do_not_scale_with_relations(
    api_client: TestClient,
    db_session: Session,
    test_engine: Engine,
) -> None:
    category = make_category(db_session)
    line = make_production_line(db_session)
    requester = login_user(db_session, api_client)
    admin = make_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        full_name="Admin",
        role=Role.ADMINISTRATEUR,
    )
    db_session.flush()
    tickets = []
    for index in range(5):
        ticket = make_ticket(
            db_session,
            category=category,
            requester=requester,
            title=f"Ticket N+1 {index}",
            assignee=admin,
            production_line=line,
        )
        db_session.flush()
        db_session.add_all(
            [
                Comment(
                    ticket_id=ticket.id,
                    user_id=admin.id,
                    content=f"Commentaire public {comment_index}",
                    is_internal=False,
                )
                for comment_index in range(2)
            ]
        )
        make_attachment(
            db_session,
            ticket=ticket,
            uploader=admin,
            file_name=f"capture-{index}.png",
            stored_name=f"stored-{index}.png",
        )
        tickets.append(ticket)
    db_session.flush()

    statements: list[str] = []

    def capture_select(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(test_engine, "before_cursor_execute", capture_select)
    try:
        statements.clear()
        list_response = api_client.get(
            "/api/v1/tickets",
            params={
                "sort_by": "ticket_number",
                "sort_order": "asc",
                "page_size": 20,
            },
        )
        list_statement_count = len(statements)

        statements.clear()
        detail_response = api_client.get(f"/api/v1/tickets/{tickets[0].id}")
        detail_statement_count = len(statements)
    finally:
        event.remove(test_engine, "before_cursor_execute", capture_select)

    assert list_response.status_code == 200, list_response.text
    list_payload = list_response.json()
    assert list_payload["total"] == 5
    assert len(list_payload["items"]) == 5
    assert all(item["assignee"]["username"] == "admin" for item in list_payload["items"])
    assert list_statement_count <= 4, statements

    assert detail_response.status_code == 200, detail_response.text
    detail_payload = detail_response.json()
    assert len(detail_payload["comments"]) == 2
    assert len(detail_payload["attachments"]) == 1
    assert detail_payload["assignee"]["username"] == "admin"
    assert detail_statement_count <= 5
