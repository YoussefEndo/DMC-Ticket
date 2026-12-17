import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Comment,
    Role,
    Ticket,
    TicketHistory,
    TicketStatus,
    TicketValidation,
    ValidationStatus,
)
from tests.auth_helpers import LOCAL_PASSWORD, login
from tests.factories import (
    make_attachment,
    make_category,
    make_ticket,
)
from tests.ticket_helpers import csrf_headers, login_user


def test_admin_detail_and_comments_include_internal_content_and_assignee(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        assignee=admin,
        title="Ticket suivi admin",
    )
    db_session.flush()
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
                content="Commentaire interne",
                is_internal=True,
                created_at=datetime(2026, 1, 1, 10, 1, tzinfo=UTC),
            ),
        ]
    )
    db_session.flush()
    ticket_id = str(ticket.id)

    detail = api_client.get(f"/api/v1/tickets/{ticket_id}")
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["requester"]["username"] == "demandeur"
    assert payload["assignee"]["username"] == "admin"
    assert [comment["content"] for comment in payload["comments"]] == [
        "Commentaire public",
        "Commentaire interne",
    ]
    assert "password_hash" not in detail.text

    comments = api_client.get(f"/api/v1/tickets/{ticket_id}/comments")
    assert comments.status_code == 200
    assert [comment["content"] for comment in comments.json()] == [
        "Commentaire public",
        "Commentaire interne",
    ]


def test_admin_updates_requester_fields_assignment_and_history(
    api_client: TestClient,
    db_session: Session,
    ) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
    )
    db_session.flush()
    ticket_id = str(ticket.id)
    admin_id = str(admin.id)

    response = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={
            "incident_start_datetime": datetime(2026, 12, 16, 8, 30, tzinfo=UTC).isoformat(),
            "machine_id": " 2200t ",
            "mold_id": " 8888 ",
            "references_to_declare": ["REF-A", "REF-B"],
            "description": "Description complétée",
            "error_message": "Erreur complétée",
            "assigned_to": admin_id,
        },
        headers=csrf_headers(api_client),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["machine_id"] == "2200T"
    assert payload["mold_id"] == "8888"
    assert payload["references_to_declare"] == ["REF-A", "REF-B"]
    assert payload["description"] == "Description complétée"
    assert payload["error_message"] == "Erreur complétée"
    assert payload["assignee"]["id"] == admin_id
    assert payload["status"] == "NOUVEAU"
    for legacy_field in ("title", "category", "production_line", "mold_reference", "problem_date"):
        assert legacy_field not in payload

    db_session.expire_all()
    entries = list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
            .order_by(TicketHistory.created_at.asc())
        ).scalars()
    )
    assert {entry.action for entry in entries} == {
        "TICKET_UPDATED",
        "ASSIGNMENT_CHANGED",
    }
    update_entry = next(e for e in entries if e.action == "TICKET_UPDATED")
    assert update_entry.user_id == admin.id
    assert "Description complétée" in update_entry.new_value
    assert "Description du ticket de test" in update_entry.old_value
    assignment_entry = next(e for e in entries if e.action == "ASSIGNMENT_CHANGED")
    assert assignment_entry.user_id == admin.id
    assert assignment_entry.old_value is None
    assert assignment_entry.new_value == admin_id

    unassign = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"assigned_to": None},
        headers=csrf_headers(api_client),
    )
    assert unassign.status_code == 200, unassign.text
    assert unassign.json()["assignee"] is None
    db_session.expire_all()
    assignment_entries = list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
            .where(TicketHistory.action == "ASSIGNMENT_CHANGED")
            .order_by(TicketHistory.created_at.asc())
        ).scalars()
    )
    assert len(assignment_entries) == 2
    assert {entry.new_value for entry in assignment_entries} == {None, admin_id}

    history_response = api_client.get(f"/api/v1/tickets/{ticket_id}/history")
    assert history_response.status_code == 200
    history_payload = history_response.json()
    assert [entry["action"] for entry in history_payload] == [
        "TICKET_UPDATED",
        "ASSIGNMENT_CHANGED",
        "ASSIGNMENT_CHANGED",
    ]
    assert all(entry["user"]["username"] == "admin" for entry in history_payload)


def test_admin_can_reclassify_incident_type_with_history(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    ticket_id = str(ticket.id)

    reclassify = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"incident_type": "MISSING_DECLARATION"},
        headers=csrf_headers(api_client),
    )
    assert reclassify.status_code == 200, reclassify.text
    assert reclassify.json()["incident_type"] == "MISSING_DECLARATION"

    correction = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"incident_type": "ERRONEOUS_DECLARATION"},
        headers=csrf_headers(api_client),
    )
    assert correction.status_code == 200, correction.text
    assert correction.json()["incident_type"] == "ERRONEOUS_DECLARATION"

    invalid = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"incident_type": "INCONNU"},
        headers=csrf_headers(api_client),
    )
    assert invalid.status_code == 422

    clear = api_client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"incident_type": None},
        headers=csrf_headers(api_client),
    )
    assert clear.status_code == 200, clear.text
    assert clear.json()["incident_type"] is None

    db_session.expire_all()
    entries = list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
            .where(TicketHistory.action == "TICKET_UPDATED")
            .order_by(TicketHistory.created_at.asc(), TicketHistory.id.asc())
        ).scalars()
    )
    assert len(entries) == 3
    assert all(entry.user_id == admin.id for entry in entries)
    assert [json.loads(entry.new_value)["incident_type"] for entry in entries] == [
        "MISSING_DECLARATION",
        "ERRONEOUS_DECLARATION",
        None,
    ]
    assert [json.loads(entry.old_value)["incident_type"] for entry in entries] == [
        None,
        "MISSING_DECLARATION",
        "ERRONEOUS_DECLARATION",
    ]
    db_session.expire_all()
    assert db_session.get(Ticket, UUID(ticket_id)).incident_type is None


def test_admin_update_rejects_invalid_assignment_references_and_closed_ticket(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    inactive_admin = login_user(
        db_session,
        api_client,
        username="admin-inactif",
        role=Role.ADMINISTRATEUR,
    )
    inactive_admin.is_active = False
    db_session.flush()
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    closed_ticket = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Clôturé",
        status=TicketStatus.CLOTURE,
        assignee=admin,
    )
    db_session.flush()
    ticket_id = str(ticket.id)
    closed_id = str(closed_ticket.id)

    invalid_updates = [
        {"assigned_to": str(inactive_admin.id)},
        {"assigned_to": str(requester.id)},
        {"assigned_to": str(uuid4())},
    ]
    for body in invalid_updates:
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 400, (body, response.text)

    for body in (
        {},
        {"description": "Modification interdite"},
        {"assigned_to": None},
        {"incident_type": "MISSING_DECLARATION"},
    ):
        response = api_client.patch(
            f"/api/v1/tickets/{closed_id}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 400, (body, response.text)

    protected_payloads = [
        {"status": "EN_COURS"},
        {"requester_id": str(uuid4())},
        {"ticket_number": "DMC-999999"},
        {"id": str(uuid4())},
        {"title": "Titre"},
        {"title": None},
        {"category_id": str(uuid4())},
        {"category_id": None},
        {"production_line_id": str(uuid4())},
        {"mold_reference": "M-204"},
        {"problem_date": "2026-12-10"},
        {"uap": "UAP1"},
        {"source": "EMAIL"},
        {"email_subject": "Sujet"},
        {"declaration_completeness": "COMPLETE"},
        {"description": None},
        {"description": "   "},
        {"description": "x" * 20_001},
        {"machine_id": None},
        {"mold_id": "   "},
        {"references_to_declare": ["  "]},
        {"assigned_to": "not-a-uuid"},
    ]
    for body in protected_payloads:
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}",
            json=body,
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 422, (body, response.text)

    db_session.expire_all()
    refreshed = db_session.get(Ticket, UUID(ticket_id))
    refreshed_closed = db_session.get(Ticket, UUID(closed_id))
    assert refreshed is not None
    assert refreshed.title == "Ticket de test"
    assert refreshed.description == "Description du ticket de test"
    assert refreshed.assigned_to is None
    assert refreshed.category_id == category.id
    assert refreshed.production_line_id is None
    assert refreshed_closed is not None
    assert refreshed_closed.title == "Clôturé"
    assert refreshed_closed.status is TicketStatus.CLOTURE
    assert (
        db_session.execute(
            select(func.count())
            .select_from(TicketHistory)
            .where(TicketHistory.ticket_id.in_([ticket.id, closed_ticket.id]))
        ).scalar_one()
        == 0
    )


def test_admin_can_follow_linear_status_workflow_with_atomic_history(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    attachment = make_attachment(
        db_session,
        ticket=ticket,
        uploader=requester,
        file_name="capture-workflow.png",
        stored_name="capture-workflow.png",
    )
    db_session.flush()
    db_session.add(
        TicketValidation(
            ticket_id=ticket.id,
            attachment_id=attachment.id,
            validated_by=admin.id,
            status=ValidationStatus.APPROVED,
            comment="Capture conforme",
            validated_at=datetime.now(UTC),
        )
    )
    db_session.flush()
    ticket_id = str(ticket.id)

    transitions = ["EN_COURS", "EN_ATTENTE_VALIDATION", "CLOTURE"]
    for target in transitions:
        response = api_client.patch(
            f"/api/v1/tickets/{ticket_id}/status",
            json={"status": target},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == target

    db_session.expire_all()
    refreshed = db_session.get(Ticket, UUID(ticket_id))
    assert refreshed is not None
    assert refreshed.status is TicketStatus.CLOTURE
    entries = list(
        db_session.execute(
            select(TicketHistory)
            .where(TicketHistory.ticket_id == UUID(ticket_id))
            .order_by(TicketHistory.created_at.asc())
        ).scalars()
    )
    assert [entry.action for entry in entries] == [
        "STATUS_CHANGED",
        "STATUS_CHANGED",
        "STATUS_CHANGED",
        "TICKET_CLOSED",
    ]
    assert [(entry.old_value, entry.new_value) for entry in entries[:3]] == [
        ("NOUVEAU", "EN_COURS"),
        ("EN_COURS", "EN_ATTENTE_VALIDATION"),
        ("EN_ATTENTE_VALIDATION", "CLOTURE"),
    ]
    assert entries[3].old_value is None
    assert str(attachment.id) in entries[3].new_value
    assert all(entry.user_id == admin.id for entry in entries)
    assert all(entry.created_at.tzinfo is not None for entry in entries)

    history = api_client.get(f"/api/v1/tickets/{ticket_id}/history")
    assert history.status_code == 200
    assert [entry["action"] for entry in history.json()] == [
        "STATUS_CHANGED",
        "STATUS_CHANGED",
        "STATUS_CHANGED",
        "TICKET_CLOSED",
    ]
    assert all(entry["user"]["id"] == str(admin.id) for entry in history.json())


def test_admin_status_transition_rejects_same_invalid_and_forbidden_calls(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    nouveau = make_ticket(
        db_session,
        category=category,
        requester=requester,
        title="Nouveau",
    )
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
        title="Attente",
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
    nouveau_id = str(nouveau.id)

    requester_attempt = api_client.patch(
        f"/api/v1/tickets/{nouveau_id}/status",
        json={"status": "EN_COURS"},
        headers=csrf_headers(api_client),
    )
    assert requester_attempt.status_code == 403

    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )

    invalid_transitions = [
        (nouveau, "NOUVEAU"),
        (nouveau, "EN_ATTENTE_VALIDATION"),
        (nouveau, "CLOTURE"),
        (en_cours, "NOUVEAU"),
        (en_cours, "EN_COURS"),
        (en_cours, "CLOTURE"),
        (attente, "EN_COURS"),
        (cloture, "EN_COURS"),
        (cloture, "CLOTURE"),
    ]
    for ticket, target in invalid_transitions:
        response = api_client.patch(
            f"/api/v1/tickets/{ticket.id}/status",
            json={"status": target},
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 400, (ticket.title, target, response.text)

    assert (
        api_client.patch(
            f"/api/v1/tickets/{uuid4()}/status",
            json={"status": "EN_COURS"},
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )
    assert (
        api_client.patch(
            f"/api/v1/tickets/{nouveau_id}/status",
            json={"status": "ANNULE"},
            headers=csrf_headers(api_client),
        ).status_code
        == 422
    )
    assert (
        api_client.patch(
            f"/api/v1/tickets/{nouveau_id}/status",
            json={"status": "EN_COURS", "user_id": str(uuid4())},
            headers=csrf_headers(api_client),
        ).status_code
        == 422
    )
    assert (
        api_client.patch(
            f"/api/v1/tickets/{nouveau_id}/status",
            json={},
            headers=csrf_headers(api_client),
        ).status_code
        == 422
    )

    db_session.expire_all()
    assert db_session.get(Ticket, nouveau.id).status is TicketStatus.NOUVEAU
    assert db_session.get(Ticket, en_cours.id).status is TicketStatus.EN_COURS
    assert db_session.get(Ticket, attente.id).status is TicketStatus.EN_ATTENTE_VALIDATION
    assert db_session.get(Ticket, cloture.id).status is TicketStatus.CLOTURE
    assert (
        db_session.execute(select(func.count()).select_from(TicketHistory)).scalar_one()
        == 0
    )

    approved_attachment = make_attachment(
        db_session,
        ticket=attente,
        uploader=requester,
        file_name="capture-finale.png",
        stored_name="capture-finale.png",
    )
    db_session.flush()
    db_session.add(
        TicketValidation(
            ticket_id=attente.id,
            attachment_id=approved_attachment.id,
            validated_by=admin.id,
            status=ValidationStatus.APPROVED,
            comment="Capture conforme",
            validated_at=datetime.now(UTC),
        )
    )
    db_session.flush()
    valid_final = api_client.patch(
        f"/api/v1/tickets/{attente.id}/status",
        json={"status": "CLOTURE"},
        headers=csrf_headers(api_client),
    )
    assert valid_final.status_code == 200, valid_final.text
    assert valid_final.json()["status"] == "CLOTURE"


def test_admin_can_cancel_active_tickets_using_existing_terminal_status(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    tickets = [
        make_ticket(
            db_session,
            category=category,
            requester=requester,
            title="Nouveau",
            status=TicketStatus.NOUVEAU,
        ),
        make_ticket(
            db_session,
            category=category,
            requester=requester,
            title="En cours",
            status=TicketStatus.EN_COURS,
        ),
        make_ticket(
            db_session,
            category=category,
            requester=requester,
            title="Attente",
            status=TicketStatus.EN_ATTENTE_VALIDATION,
        ),
        make_ticket(
            db_session,
            category=category,
            requester=requester,
            title="Clôturé",
            status=TicketStatus.CLOTURE,
        ),
    ]
    db_session.flush()
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )

    for ticket in tickets[:3]:
        response = api_client.post(
            f"/api/v1/tickets/{ticket.id}/cancel",
            headers=csrf_headers(api_client),
        )
        assert response.status_code == 204, response.text

    closed_cancel = api_client.post(
        f"/api/v1/tickets/{tickets[3].id}/cancel",
        headers=csrf_headers(api_client),
    )
    assert closed_cancel.status_code == 400
    assert (
        api_client.post(
            f"/api/v1/tickets/{uuid4()}/cancel",
            headers=csrf_headers(api_client),
        ).status_code
        == 404
    )

    original_statuses = [
        TicketStatus.NOUVEAU,
        TicketStatus.EN_COURS,
        TicketStatus.EN_ATTENTE_VALIDATION,
    ]
    db_session.expire_all()
    for ticket, original_status in zip(tickets[:3], original_statuses, strict=True):
        refreshed = db_session.get(Ticket, ticket.id)
        assert refreshed is not None
        assert refreshed.status is TicketStatus.CLOTURE
        entries = list(
            db_session.execute(
                select(TicketHistory)
                .where(TicketHistory.ticket_id == ticket.id)
                .order_by(TicketHistory.created_at.asc())
            ).scalars()
        )
        assert len(entries) == 1
        assert entries[0].action == "TICKET_CANCELLED"
        assert entries[0].old_value == original_status.value
        assert entries[0].new_value == "CLOTURE"
        assert entries[0].user_id == admin.id

    closed = db_session.get(Ticket, tickets[3].id)
    assert closed is not None
    assert (
        db_session.execute(
            select(func.count())
            .select_from(TicketHistory)
            .where(TicketHistory.ticket_id == tickets[3].id)
        ).scalar_one()
        == 0
    )


def test_admin_creates_public_and_internal_comments_with_forced_author(
    api_client: TestClient,
    db_session: Session,
) -> None:
    category = make_category(db_session)
    db_session.flush()
    requester = login_user(db_session, api_client, username="demandeur")
    admin = login_user(
        db_session,
        api_client,
        username="admin",
        role=Role.ADMINISTRATEUR,
    )
    ticket = make_ticket(db_session, category=category, requester=requester)
    db_session.flush()
    ticket_id = str(ticket.id)

    public = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "  Commentaire admin public  "},
        headers=csrf_headers(api_client),
    )
    assert public.status_code == 201, public.text
    assert public.json()["content"] == "Commentaire admin public"
    assert public.json()["is_internal"] is False
    assert public.json()["user"]["id"] == str(admin.id)

    internal = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={"content": "Note interne", "is_internal": True},
        headers=csrf_headers(api_client),
    )
    assert internal.status_code == 201, internal.text
    assert internal.json()["is_internal"] is True
    assert internal.json()["user"]["id"] == str(admin.id)

    spoof = api_client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        json={
            "content": "Usurpation",
            "is_internal": "not-a-bool",
            "user_id": str(uuid4()),
        },
        headers=csrf_headers(api_client),
    )
    assert spoof.status_code == 422

    db_session.expire_all()
    comments = list(
        db_session.execute(
            select(Comment)
            .where(Comment.ticket_id == ticket.id)
            .order_by(Comment.created_at.asc())
        ).scalars()
    )
    assert len(comments) == 2
    assert all(comment.user_id == admin.id for comment in comments)
    assert {comment.is_internal for comment in comments} == {False, True}
    assert "password_hash" not in internal.text

    assert (
        login(api_client, username="demandeur", password=LOCAL_PASSWORD).status_code
        == 200
    )
    requester_view = api_client.get(f"/api/v1/tickets/{ticket_id}")
    assert requester_view.status_code == 200
    assert [comment["content"] for comment in requester_view.json()["comments"]] == [
        "Commentaire admin public"
    ]
    assert "Note interne" not in requester_view.text
