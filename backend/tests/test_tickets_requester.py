from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Comment, Role, Ticket, TicketHistory, TicketStatus
from app.models.enums import TicketSource
from tests.auth_helpers import LOCAL_PASSWORD, login
from tests.factories import (
    make_attachment,
    make_category,
    make_ticket,
)
from tests.ticket_helpers import (
    create_ticket,
    csrf_headers,
    login_user,
    make_ticket_payload,
)


def test_anonymous_cannot_access_ticket_endpoints(
    api_client: TestClient,
    db_session: Session,
) -> None:
    missing_id = uuid4()

    assert api_client.get("/api/v1/tickets").status_code == 401
    assert api_client.get(f"/api/v1/tickets/{missing_id}").status_code == 401
    assert (
        api_client.post(
            "/api/v1/tickets",
            json=make_ticket_payload(),
        ).status_code
        == 401
    )
    assert (
        api_client.patch(
            f"/api/v1/tickets/{missing_id}",
            json={"description": "Description"},
        ).status_code
        == 401
    )
    assert api_client.post(f"/api/v1/tickets/{missing_id}/cancel").status_code == 401
    assert (
        api_client.patch(
            f"/api/v1/tickets/{missing_id}/status",
            json={"status": "EN_COURS"},
        ).status_code
        == 401
    )
    assert (
        api_client.get(f"/api/v1/tickets/{missing_id}/comments").status_code == 401
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{missing_id}/comments",
            json={"content": "Commentaire"},
        ).status_code
        == 401
    )
    assert api_client.get(f"/api/v1/tickets/{missing_id}/history").status_code == 401


def test_requester_can_create_ticket_with_generated_number_and_history(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(db_session, api_client)
    requester_id = requester.id
    incident_start = datetime(2026, 12, 16, 8, 30, tzinfo=UTC)

    response = create_ticket(
        api_client,
        incident_start_datetime=incident_start,
        machine_id=" 1301t ",
        mold_id=" 5917 ",
        references_to_declare=[" 409350203NTN ", "ABC123"],
        description="  Présence d'huile sous le vérin.  ",
        error_message="  Erreur 42  ",
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["ticket_number"] == "DMC-000001"
    assert payload["description"] == "Présence d'huile sous le vérin."
    assert payload["machine_id"] == "1301T"
    assert payload["mold_id"] == "5917"
    assert payload["references_to_declare"] == ["409350203NTN", "ABC123"]
    assert payload["error_message"] == "Erreur 42"
    assert payload["status"] == "NOUVEAU"
    assert payload["requester"]["id"] == str(requester_id)
    assert payload["requester"]["username"] == "demandeur"
    assert payload["assignee"] is None
    assert "title" not in payload
    assert "category" not in payload
    assert "production_line" not in payload
    assert "mold_reference" not in payload
    assert "problem_date" not in payload
    created_at = datetime.fromisoformat(payload["created_at"])
    updated_at = datetime.fromisoformat(payload["updated_at"])
    assert created_at.tzinfo is not None
    assert updated_at.tzinfo is not None
    assert "password_hash" not in response.text
    assert "test-password-hash" not in response.text

    db_session.expire_all()
    ticket = db_session.execute(select(Ticket)).scalar_one()
    assert ticket.status is TicketStatus.NOUVEAU
    assert ticket.requester_id == requester_id
    # Internal legacy columns stay populated for DB compatibility.
    assert ticket.title == "Déclaration DMC UAP1 – 1301T – 5917"
    assert ticket.category.name == "Déclaration d'incident DMC"
    assert ticket.production_line_id is None
    assert ticket.uap == "UAP1"
    assert ticket.source is TicketSource.APPLICATION
    assert ticket.incident_start_datetime == incident_start
    history = db_session.execute(select(TicketHistory)).scalar_one()
    assert history.ticket_id == ticket.id
    assert history.user_id == requester_id
    assert history.action == "TICKET_CREATED"
    assert history.old_value is None
    assert history.new_value == "DMC-000001"
    assert history.created_at.tzinfo is not None


def test_admin_cannot_create_ticket(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )

    response = create_ticket(api_client)

    assert response.status_code == 403
    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(Ticket)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count()).select_from(TicketHistory)
        ).scalar_one()
        == 0
    )


def test_ticket_creation_rejects_legacy_payload_fields(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    legacy_overrides = [
        {"title": "Titre legacy"},
        {"category_id": str(uuid4())},
        {"production_line_id": str(uuid4())},
        {"mold_reference": "M-204"},
        {"problem_date": "2026-12-10"},
        {"uap": "UAP1"},
        {"source": "EMAIL"},
        {"declaration_completeness": "COMPLETE"},
        {"email_subject": "Sujet"},
        {"email_sender": "sender@example.com"},
        {"email_body": "Corps"},
    ]
    for overrides in legacy_overrides:
        payload = make_ticket_payload(**overrides)
        response = api_client.post(
            "/api/v1/tickets",
            json=payload,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (overrides, response.text)

    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(Ticket)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count()).select_from(TicketHistory)
        ).scalar_one()
        == 0
    )


def test_ticket_creation_validates_fields_and_cleans_optional_values(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)

    minimal = create_ticket(
        api_client,
        error_message="   ",
    )
    assert minimal.status_code == 201, minimal.text
    assert minimal.json()["error_message"] is None
    assert minimal.json()["ticket_number"] == "DMC-000001"

    invalid_payloads = [
        {"machine_id": "   "},
        {"machine_id": "x" * 51},
        {"mold_id": ""},
        {"mold_id": "x" * 51},
        {"references_to_declare": []},
        {"references_to_declare": ["   "]},
        {"references_to_declare": "pas-une-liste"},
        {"references_to_declare": ["r" * 121]},
        {"description": "   "},
        {"description": "x" * 20_001},
        {"incident_start_datetime": "not-a-datetime"},
        {
            "incident_start_datetime": (
                datetime.now(UTC) + timedelta(days=10)
            ).isoformat()
        },
        {"status": "EN_COURS"},
        {"requester_id": str(uuid4())},
        {"ticket_number": "DMC-999999"},
        {"assigned_to": str(uuid4())},
    ]
    for overrides in invalid_payloads:
        payload = make_ticket_payload(**overrides)
        response = api_client.post(
            "/api/v1/tickets",
            json=payload,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (overrides, response.text)

    missing_description = make_ticket_payload()
    missing_description.pop("description")
    response = api_client.post(
        "/api/v1/tickets",
        json=missing_description,
        headers=csrf_headers(api_client),
    )
    assert response.status_code == 422

    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(Ticket)).scalar_one() == 1


def test_requester_list_only_own_tickets_with_pagination(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(db_session, api_client, username="alice")
    requester_id = requester.id
    for index in range(3):
        response = create_ticket(
            api_client,
            machine_id=f"130{index}T",
            description=f"Déclaration Alice {index + 1}",
        )
        assert response.status_code == 201, response.text

    other = login_user(db_session, api_client, username="bob")
    other_id = other.id
    for index in range(2):
        response = create_ticket(
            api_client,
            machine_id=f"220{index}T",
            description=f"Déclaration Bob {index + 1}",
        )
        assert response.status_code == 201, response.text

    assert login(api_client, username="alice", password=LOCAL_PASSWORD).status_code == 200

    first_page = api_client.get(
        "/api/v1/tickets",
        params={
            "page": 1,
            "page_size": 2,
            "sort_by": "ticket_number",
            "sort_order": "asc",
        },
    )
    assert first_page.status_code == 200, first_page.text
    payload = first_page.json()
    assert payload["total"] == 3
    assert payload["page"] == 1
    assert payload["page_size"] == 2
    assert payload["total_pages"] == 2
    assert len(payload["items"]) == 2
    assert all(item["requester"]["id"] == str(requester_id) for item in payload["items"])
    assert all(item["requester"]["id"] != str(other_id) for item in payload["items"])
    assert [item["ticket_number"] for item in payload["items"]] == [
        "DMC-000001",
        "DMC-000002",
    ]

    second_page = api_client.get(
        "/api/v1/tickets",
        params={
            "page": 2,
            "page_size": 2,
            "sort_by": "ticket_number",
            "sort_order": "asc",
        },
    )
    assert second_page.status_code == 200
    assert [item["ticket_number"] for item in second_page.json()["items"]] == [
        "DMC-000003"
    ]

    empty_page = api_client.get("/api/v1/tickets", params={"page": 5, "page_size": 2})
    assert empty_page.status_code == 200
    assert empty_page.json()["items"] == []
    assert empty_page.json()["total"] == 3
    assert empty_page.json()["page"] == 5
    assert empty_page.json()["page_size"] == 2
    assert empty_page.json()["total_pages"] == 2


def test_admin_lists_all_tickets(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    alice = login_user(db_session, api_client, username="alice")
    login_user(db_session, api_client, username="bob")
    first = create_ticket(api_client, machine_id="1301T")
    assert first.status_code == 201
    alice_ticket = make_ticket(
        db_session,
        category=category,
        requester=alice,
        title="Ticket Alice",
    )
    db_session.flush()

    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    assert admin.role is Role.ADMINISTRATEUR

    response = api_client.get(
        "/api/v1/tickets",
        params={"sort_by": "ticket_number", "sort_order": "asc"},
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 2
    assert {item["id"] for item in payload["items"]} == {
        first.json()["id"],
        str(alice_ticket.id),
    }
    assert {item["requester"]["username"] for item in payload["items"]} == {
        "alice",
        "bob",
    }


def test_ticket_list_filters_search_and_sorting(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client)

    base_time = datetime(2026, 1, 10, 10, 0, tzinfo=UTC)
    first = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Fuite d'huile",
        description="Presse hydraulique numéro 3",
        machine_id="1301T",
        mold_id="5917",
        references_to_declare=["REF-A"],
        incident_start_datetime=base_time - timedelta(days=1),
        status=TicketStatus.NOUVEAU,
        created_at=base_time,
    )
    second = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Capteur défectueux",
        description="Ligne de conditionnement",
        machine_id="1200T",
        mold_id="1111",
        references_to_declare=["REF-B"],
        incident_start_datetime=base_time,
        status=TicketStatus.EN_COURS,
        created_at=base_time + timedelta(days=2),
    )
    third = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Bruit anormal",
        description="Moteur principal",
        machine_id="1301T",
        mold_id="2222",
        references_to_declare=["REF-A"],
        incident_start_datetime=base_time + timedelta(days=2),
        status=TicketStatus.CLOTURE,
        created_at=base_time + timedelta(days=4),
    )
    db_session.flush()
    first_id, second_id, third_id = str(first.id), str(second.id), str(third.id)
    first_number = first.ticket_number
    second_number = second.ticket_number

    def ticket_ids(**params: object) -> list[str]:
        response = api_client.get("/api/v1/tickets", params=params)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    assert ticket_ids(status="EN_COURS") == [second_id]
    assert set(ticket_ids(machine_id="1301t")) == {first_id, third_id}
    assert set(ticket_ids(mold_id="1111")) == {second_id}
    assert set(ticket_ids(reference="REF-A")) == {first_id, third_id}
    assert set(ticket_ids(search="huile")) == {first_id}
    assert set(ticket_ids(search=second_number)) == {second_id}
    assert set(ticket_ids(search="conditionnement")) == {second_id}
    assert set(ticket_ids(search="%")) == set()
    assert set(ticket_ids(search="_")) == set()
    assert set(ticket_ids(search="' OR 1=1 --")) == set()
    assert set(
        ticket_ids(
            created_from=(base_time + timedelta(days=1)).isoformat(),
            created_to=(base_time + timedelta(days=3)).isoformat(),
        )
    ) == {second_id}
    assert set(
        ticket_ids(
            incident_from=base_time.isoformat(),
            incident_to=(base_time + timedelta(days=2, hours=1)).isoformat(),
        )
    ) == {second_id, third_id}
    assert ticket_ids(sort_by="ticket_number", sort_order="asc") == [
        first_id,
        second_id,
        third_id,
    ]
    assert ticket_ids(sort_by="ticket_number", sort_order="desc") == [
        third_id,
        second_id,
        first_id,
    ]
    assert ticket_ids(sort_by="created_at", sort_order="desc") == [
        third_id,
        second_id,
        first_id,
    ]
    assert {first_number, second_number}

    for removed_sort in ("title", "problem_date"):
        assert (
            api_client.get(
                "/api/v1/tickets", params={"sort_by": removed_sort}
            ).status_code
            == 422
        )
    assert (
        api_client.get(
            "/api/v1/tickets", params={"sort_by": "password_hash"}
        ).status_code
        == 422
    )
    assert (
        api_client.get(
            "/api/v1/tickets", params={"sort_order": "sideways"}
        ).status_code
        == 422
    )
    assert api_client.get("/api/v1/tickets", params={"page": 0}).status_code == 422
    assert api_client.get("/api/v1/tickets", params={"page_size": 0}).status_code == 422
    assert (
        api_client.get("/api/v1/tickets", params={"page_size": 101}).status_code == 422
    )
    assert (
        api_client.get("/api/v1/tickets", params={"status": "ANNULE"}).status_code
        == 422
    )
    assert (
        api_client.get("/api/v1/tickets", params={"search": "x" * 101}).status_code
        == 422
    )
    assert (
        api_client.get(
            "/api/v1/tickets",
            params={
                "created_from": (base_time + timedelta(days=3)).isoformat(),
                "created_to": base_time.isoformat(),
            },
        ).status_code
        == 400
    )


def test_requester_ticket_detail_contains_relations_attachments_and_public_comments_only(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(db_session, api_client)
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    created = create_ticket(api_client)
    assert created.status_code == 201
    ticket_id = created.json()["id"]

    db_session.expire_all()
    ticket = db_session.get(Ticket, UUID(ticket_id))
    assert ticket is not None
    ticket.assigned_to = admin.id
    db_session.add_all(
        [
            Comment(
                ticket_id=ticket.id,
                user_id=admin.id,
                content="Commentaire public",
                is_internal=False,
                created_at=datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
            ),
            Comment(
                ticket_id=ticket.id,
                user_id=admin.id,
                content="Commentaire interne secret",
                is_internal=True,
                created_at=datetime(2026, 1, 1, 10, 1, tzinfo=UTC),
            ),
        ]
    )
    attachment = make_attachment(
        db_session,
        ticket=ticket,
        uploader=admin,
        file_name="capture.png",
        stored_name="stored-secret.png",
    )
    db_session.flush()

    response = api_client.get(f"/api/v1/tickets/{ticket_id}")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["id"] == ticket_id
    assert payload["requester"]["id"] == str(requester.id)
    assert payload["requester"]["username"] == "demandeur"
    assert "category" not in payload
    assert "production_line" not in payload
    assert payload["machine_id"] == "1301T"
    assert payload["mold_id"] == "5917"
    assert payload["references_to_declare"] == ["REF-001"]
    assert payload["assignee"]["id"] == str(admin.id)
    assert payload["assignee"]["username"] == "admin"
    assert len(payload["attachments"]) == 1
    attachment_payload = payload["attachments"][0]
    assert attachment_payload["id"] == str(attachment.id)
    assert attachment_payload["file_name"] == "capture.png"
    assert attachment_payload["mime_type"] == "image/png"
    assert attachment_payload["file_size"] == 1024
    assert attachment_payload["attachment_type"] == "SCREENSHOT"
    assert "file_path" not in attachment_payload
    assert "stored_name" not in attachment_payload
    assert [comment["content"] for comment in payload["comments"]] == [
        "Commentaire public"
    ]
    assert payload["comments"][0]["user"]["username"] == "admin"
    assert "Commentaire interne secret" not in response.text
    assert "password_hash" not in response.text
    assert "test-password-hash" not in response.text
    assert "stored-secret.png" not in response.text


def test_requester_cannot_access_another_users_ticket(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    alice = login_user(db_session, api_client, username="alice")
    alice_ticket = make_ticket(
        db_session,
        category=category,
        requester=alice,
        title="Ticket Alice privé",
    )
    db_session.flush()
    alice_ticket_id = str(alice_ticket.id)

    login_user(db_session, api_client, username="bob")

    assert api_client.get(f"/api/v1/tickets/{alice_ticket_id}").status_code == 404
    assert api_client.get(f"/api/v1/tickets/{alice_ticket_id}/comments").status_code == 404
    assert api_client.get(f"/api/v1/tickets/{alice_ticket_id}/history").status_code == 404
    assert (
        api_client.patch(
            f"/api/v1/tickets/{alice_ticket_id}",
            json={"description": "Tentative IDOR"},
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{alice_ticket_id}/cancel",
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/tickets/{alice_ticket_id}/comments",
            json={"content": "Tentative IDOR"},
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )

    missing_id = uuid4()
    assert api_client.get(f"/api/v1/tickets/{missing_id}").status_code == 404
    assert api_client.get(f"/api/v1/tickets/{missing_id}/comments").status_code == 404
    assert api_client.get(f"/api/v1/tickets/{missing_id}/history").status_code == 404
    assert (
        api_client.patch(
            f"/api/v1/tickets/{missing_id}",
            json={"description": "Introuvable"},
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )

    db_session.expire_all()
    ticket = db_session.get(Ticket, alice_ticket.id)
    assert ticket is not None
    assert ticket.status is TicketStatus.NOUVEAU
    assert ticket.title == "Ticket Alice privé"
    assert (
        db_session.execute(
            select(func.count())
            .select_from(TicketHistory)
            .where(TicketHistory.ticket_id == alice_ticket.id)
        ).scalar_one()
        == 0
    )


def test_requester_updates_own_new_ticket_and_history_is_recorded(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(db_session, api_client)
    created = create_ticket(api_client, error_message="Erreur initiale")
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    incident_start = datetime(2026, 12, 16, 9, 15, tzinfo=UTC)

    response = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={
            "incident_start_datetime": incident_start.isoformat(),
            "machine_id": " 2200t ",
            "mold_id": " 8888 ",
            "references_to_declare": [" REF-A ", "REF-B", "ref-a"],
            "description": "  Description modifiée  ",
            "error_message": "  Erreur modifiée  ",
        },
        headers=csrf_headers(api_client),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["description"] == "Description modifiée"
    assert payload["machine_id"] == "2200T"
    assert payload["mold_id"] == "8888"
    assert payload["references_to_declare"] == ["REF-A", "REF-B"]
    assert payload["error_message"] == "Erreur modifiée"
    assert datetime.fromisoformat(payload["incident_start_datetime"]) == incident_start
    assert payload["status"] == "NOUVEAU"
    for legacy_field in ("title", "category", "production_line", "mold_reference", "problem_date"):
        assert legacy_field not in payload

    db_session.expire_all()
    history = list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
            .order_by(TicketHistory.created_at.asc())
        ).scalars()
    )
    assert [entry.action for entry in history] == ["TICKET_CREATED", "TICKET_UPDATED"]
    update_entry = history[1]
    assert update_entry.user_id == requester.id
    assert "Description modifiée" in update_entry.new_value
    assert "REF-A" in update_entry.new_value
    assert "Description complète du ticket de test." in update_entry.old_value
    assert "Erreur initiale" in update_entry.old_value

    clear = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"error_message": None},
        headers=csrf_headers(api_client),
    )
    assert clear.status_code == 200, clear.text
    cleared = clear.json()
    assert cleared["error_message"] is None

    unchanged = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"description": "Description modifiée"},
        headers=csrf_headers(api_client),
    )
    assert unchanged.status_code == 200
    db_session.expire_all()
    history_count = db_session.execute(
        select(func.count())
        .select_from(TicketHistory)
        .where(TicketHistory.ticket_id == UUID(ticket_id))
    ).scalar_one()
    assert history_count == 3


def test_requester_update_rejects_protected_fields_invalid_values_and_advanced_status(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client)
    created = create_ticket(api_client)
    assert created.status_code == 201
    ticket_id = created.json()["id"]

    rejected_payloads = [
        {"assigned_to": str(uuid4())},
        {"status": "EN_COURS"},
        {"requester_id": str(uuid4())},
        {"ticket_number": "DMC-999999"},
        {"id": str(uuid4())},
        {"title": "Titre"},
        {"category_id": str(uuid4())},
        {"production_line_id": str(uuid4())},
        {"mold_reference": "M-204"},
        {"problem_date": "2026-12-10"},
        {"incident_type": "MISSING_DECLARATION"},
        {"uap": "UAP1"},
        {"source": "EMAIL"},
        {"email_subject": "Sujet"},
        {"declaration_completeness": "COMPLETE"},
        {"root_cause": "Interdit demandeur"},
        {"corrective_action": "Interdit demandeur"},
        {"incident_start_datetime": None},
        {"machine_id": None},
        {"mold_id": None},
        {"references_to_declare": None},
        {"description": None},
        {"machine_id": "   "},
        {"mold_id": "   "},
        {"references_to_declare": ["  "]},
        {"description": "   "},
        {"description": "x" * 20_001},
        {
            "incident_start_datetime": (
                datetime.now(UTC) + timedelta(days=2)
            ).isoformat()
        },
    ]
    for body in rejected_payloads:
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (body, response.text)

    empty = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={},
        headers=csrf_headers(api_client),
    )
    assert empty.status_code == 400

    advanced = make_ticket(
        db_session,
        category=category,
        requester=requester,
        status=TicketStatus.EN_COURS,
    )
    closed = make_ticket(
        db_session,
        category=category,
        requester=requester,
        status=TicketStatus.CLOTURE,
        title="Clôturé",
    )
    db_session.flush()
    for ticket in (advanced, closed):
        response = api_client.patch(
            f"/api/v1/tickets/{ticket.id}",
            json={"description": "Modification interdite"},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 400

    db_session.expire_all()
    original = db_session.get(Ticket, UUID(ticket_id))
    assert original is not None
    assert original.title == "Déclaration DMC UAP1 – 1301T – 5917"
    assert original.category.name == "Déclaration d'incident DMC"
    assert original.description == "Description complète du ticket de test."
    refreshed_advanced = db_session.get(Ticket, advanced.id)
    assert refreshed_advanced is not None
    assert refreshed_advanced.description == "Description du ticket de test"

    history_count = db_session.execute(
        select(func.count())
        .select_from(TicketHistory)
        .where(TicketHistory.ticket_id == UUID(ticket_id))
    ).scalar_one()
    assert history_count == 1


def test_requester_can_cancel_own_ticket_without_new_status_and_history_is_recorded(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(db_session, api_client)
    created = create_ticket(api_client)
    assert created.status_code == 201
    ticket_id = created.json()["id"]

    response = api_client.post(
        f"/api/v1/tickets/{ticket_id}/cancel",
        headers=csrf_headers(api_client),
    )

    assert response.status_code == 204, response.text
    assert response.content == b""
    db_session.expire_all()
    ticket = db_session.get(Ticket, UUID(ticket_id))
    assert ticket is not None
    assert ticket.status is TicketStatus.CLOTURE
    actions = list(
        db_session.execute(
            select(TicketHistory.action)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
            .order_by(TicketHistory.created_at.asc())
        ).scalars()
    )
    assert actions == ["TICKET_CREATED", "TICKET_CANCELLED"]
    cancel_entry = db_session.execute(
        select(TicketHistory)
        .where(TicketHistory.ticket_id == UUID(ticket_id))
        .where(TicketHistory.action == "TICKET_CANCELLED")
    ).scalar_one()
    assert cancel_entry.user_id == requester.id
    assert cancel_entry.old_value == "NOUVEAU"
    assert cancel_entry.new_value == "CLOTURE"

    detail = api_client.get(f"/api/v1/tickets/{ticket_id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "CLOTURE"

    again = api_client.post(
        f"/api/v1/tickets/{ticket_id}/cancel",
        headers=csrf_headers(api_client),
    )
    assert again.status_code == 400
    db_session.expire_all()
    history_count = db_session.execute(
        select(func.count())
        .select_from(TicketHistory)
        .where(TicketHistory.ticket_id == UUID(ticket_id))
    ).scalar_one()
    assert history_count == 2


def test_requester_cancellation_depends_on_status(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client)
    en_cours = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="En cours",
        status=TicketStatus.EN_COURS,
    )
    attente = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="En attente",
        status=TicketStatus.EN_ATTENTE_VALIDATION,
    )
    cloture = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Clôturé",
        status=TicketStatus.CLOTURE,
    )
    db_session.flush()

    allowed = api_client.post(
        f"/api/v1/tickets/{en_cours.id}/cancel",
        headers=csrf_headers(api_client),
    )
    assert allowed.status_code == 204
    for ticket in (attente, cloture):
        response = api_client.post(
            f"/api/v1/tickets/{ticket.id}/cancel",
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 400
    db_session.expire_all()
    refreshed_en_cours = db_session.get(Ticket, en_cours.id)
    refreshed_attente = db_session.get(Ticket, attente.id)
    assert refreshed_en_cours is not None
    assert refreshed_en_cours.status is TicketStatus.CLOTURE
    assert refreshed_attente is not None
    assert refreshed_attente.status is TicketStatus.EN_ATTENTE_VALIDATION


def test_requester_adds_public_comment_with_forced_author_and_validation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    requester = login_user(db_session, api_client)
    created = create_ticket(api_client)
    assert created.status_code == 201
    ticket_id = created.json()["id"]

    response = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "  Information complémentaire.  "},
        headers=csrf_headers(api_client),
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["content"] == "Information complémentaire."
    assert payload["is_internal"] is False
    assert payload["user"]["id"] == str(requester.id)
    assert payload["ticket_id"] == ticket_id
    assert payload["created_at"]

    db_session.expire_all()
    comment = db_session.execute(select(Comment)).scalar_one()
    assert comment.user_id == requester.id
    assert comment.ticket_id == UUID(ticket_id)
    assert comment.is_internal is False

    spoofer = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "Usurpation", "user_id": str(uuid4())},
        headers=csrf_headers(api_client),
    )
    assert spoofer.status_code == 422

    internal = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "Interne", "is_internal": True},
        headers=csrf_headers(api_client),
    )
    assert internal.status_code == 403

    empty = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "   "},
        headers=csrf_headers(api_client),
    )
    assert empty.status_code == 422

    too_long = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "x" * 5001},
        headers=csrf_headers(api_client),
    )
    assert too_long.status_code == 422
    db_session.expire_all()
    assert db_session.execute(select(func.count()).select_from(Comment)).scalar_one() == 1


def test_requester_list_comments_hides_internal_comments(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client)
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    db_session.add_all(
        [
            Comment(
                ticket_id=ticket.id,
                user_id=admin.id,
                content="Visible",
                is_internal=False,
                created_at=datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
            ),
            Comment(
                ticket_id=ticket.id,
                user_id=admin.id,
                content="Interne",
                is_internal=True,
                created_at=datetime(2026, 1, 1, 10, 1, tzinfo=UTC),
            ),
        ]
    )
    db_session.flush()
    ticket_id = str(ticket.id)

    assert login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code == 200
    response = api_client.get(f"/api/v1/tickets/{ticket_id}/comments")
    assert response.status_code == 200
    assert [comment["content"] for comment in response.json()] == ["Visible"]

    assert login(api_client, username="admin", password=LOCAL_PASSWORD).status_code == 200
    admin_response = api_client.get(f"/api/v1/tickets/{ticket_id}/comments")
    assert admin_response.status_code == 200
    assert [comment["content"] for comment in admin_response.json()] == [
        "Visible",
        "Interne",
    ]


def test_requester_can_view_own_history_and_history_is_read_only(
    api_client: TestClient,
    db_session: Session,
) -> None:
    login_user(db_session, api_client)
    created = create_ticket(api_client)
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    assert (
        api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json={"description": "Description historique"},
            headers=csrf_headers(api_client),
        ).status_code
        == 200
    )

    response = api_client.get(f"/api/v1/tickets/{ticket_id}/history")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert [entry["action"] for entry in payload] == [
        "TICKET_CREATED",
        "TICKET_UPDATED",
    ]
    assert all(entry["user"]["username"] == "demandeur" for entry in payload)
    assert payload[0]["old_value"] is None
    assert payload[0]["new_value"] == "DMC-000001"
    assert all(entry["created_at"] for entry in payload)

    for method in ("PATCH", "PUT", "DELETE"):
        mutation = api_client.request(
            method,
            f"/api/v1/tickets/{ticket_id}/history",
            json={"action": "MODIFIED"},
            headers=csrf_headers(api_client),
        )
        assert mutation.status_code == 405
    db_session.expire_all()
    assert (
        db_session.execute(
            select(func.count())
            .select_from(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
        ).scalar_one()
        == 2
    )
