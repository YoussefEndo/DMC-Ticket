from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import Role
from tests.ticket_helpers import create_ticket, csrf_headers, login_user


def test_dashboard_summary_and_filters(api_client: TestClient, db_session: Session) -> None:
    # create as requester
    login_user(db_session, api_client, role=Role.DEMANDEUR, username="dem74", email="dem74@example.com")
    r1 = create_ticket(
        api_client,
        machine_id="1301T",
        mold_id="5917",
        incident_start_datetime=datetime(2026, 12, 16, 8, 30, tzinfo=UTC),
    )
    assert r1.status_code == 201, r1.text
    r2 = create_ticket(
        api_client,
        machine_id="1200T",
        mold_id="1111",
        references_to_declare=["REFX"],
        incident_start_datetime=datetime(2026, 12, 15, 8, 30, tzinfo=UTC),
    )
    assert r2.status_code == 201, r2.text

    # summary as admin
    login_user(db_session, api_client, role=Role.ADMINISTRATEUR, username="admin74", email="a74@example.com")
    summary = api_client.get("/api/v1/tickets/dashboard-summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["total"] >= 2
    for removed_key in (
        "erroneous_declarations",
        "missing_declarations",
        "other_incidents",
        "pending_information",
        "by_category",
        "awaiting_production_validation",
        "production_validation_failed",
    ):
        assert removed_key not in body
    assert "EN_ATTENTE_VALIDATION" in {
        row["status"] for row in body["by_status"]
    }
    for endpoint in (
        "/api/v1/tickets",
        "/api/v1/tickets/dashboard-summary",
    ):
        removed_filter = api_client.get(
            endpoint,
            params={"production_validation_status": "AWAITING_PRODUCTION"},
        )
        assert removed_filter.status_code == 422, removed_filter.text
    assert any(row["machine_id"] == "1301T" for row in body["by_machine"])
    assert any(row["mold_id"] == "5917" for row in body["by_mold"])

    # real status filter remains available
    ticket_id = r1.json()["id"]
    for target in ("EN_COURS", "EN_ATTENTE_VALIDATION"):
        transition = api_client.patch(
            f"/api/v1/tickets/{ticket_id}/status",
            json={"status": target},
            headers=csrf_headers(api_client),
        )
        assert transition.status_code == 200, transition.text
    awaiting = api_client.get(
        "/api/v1/tickets",
        params={"status": "EN_ATTENTE_VALIDATION"},
    )
    assert awaiting.status_code == 200
    assert any(row["id"] == ticket_id for row in awaiting.json()["items"])

    # machine filter
    flt = api_client.get("/api/v1/tickets", params={"machine_id": "1301T"})
    assert flt.status_code == 200
    items = flt.json()["items"]
    assert all(i["machine_id"] == "1301T" for i in items)
    assert len(items) >= 1

    # mold filter
    mold_filter = api_client.get("/api/v1/tickets", params={"mold_id": "1111"})
    assert mold_filter.status_code == 200
    assert any(i["machine_id"] == "1200T" for i in mold_filter.json()["items"])

    # reference filter
    ref = api_client.get("/api/v1/tickets", params={"reference": "REFX"})
    assert ref.status_code == 200
    assert any("REFX" in (i.get("references_to_declare") or []) for i in ref.json()["items"])

    # incident date filter
    incident_filter = api_client.get(
        "/api/v1/tickets",
        params={"incident_from": datetime(2026, 12, 16, tzinfo=UTC).isoformat()},
    )
    assert incident_filter.status_code == 200
    assert all(
        item["machine_id"] != "1200T" or item["incident_start_datetime"] >= "2026-12-16"
        for item in incident_filter.json()["items"]
    )
