from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.core.security import CSRF_HEADER_NAME, CSRF_TOKEN_COOKIE
from app.models import Role, User
from tests.auth_helpers import LOCAL_PASSWORD, login, make_local_user


def csrf_headers(
    client: TestClient, token: str | None = None
) -> dict[str, str]:
    value = token if token is not None else client.cookies.get(CSRF_TOKEN_COOKIE)
    return {CSRF_HEADER_NAME: value} if value else {}


def login_user(
    db_session: Session,
    client: TestClient,
    *,
    username: str = "demandeur",
    email: str | None = None,
    full_name: str | None = None,
    role: Role = Role.DEMANDEUR,
    password: str = LOCAL_PASSWORD,
) -> User:
    user = make_local_user(
        db_session,
        username=username,
        email=email or f"{username}@dmc.local",
        full_name=full_name or f"Utilisateur {username}",
        role=role,
        password=password,
    )
    db_session.flush()
    response = login(client, username=username, password=password)
    assert response.status_code == 200, response.text
    return user


def make_ticket_payload(
    *,
    incident_start_datetime: datetime | str | None = None,
    machine_id: str | None = "1301T",
    mold_id: str | None = "5917",
    references_to_declare: list[str] | None = None,
    description: str = "Description complète du ticket de test.",
    **overrides: object,
) -> dict[str, object]:
    if incident_start_datetime is None:
        incident_start_datetime = (
            datetime.now(UTC) - timedelta(hours=1)
        ).replace(microsecond=0)
    payload: dict[str, object] = {
        "incident_start_datetime": incident_start_datetime,
        "machine_id": machine_id,
        "mold_id": mold_id,
        "references_to_declare": (
            references_to_declare
            if references_to_declare is not None
            else ["REF-001"]
        ),
        "description": description,
    }
    payload.update(overrides)
    for key, value in list(payload.items()):
        if isinstance(value, UUID):
            payload[key] = str(value)
        elif isinstance(value, datetime):
            payload[key] = value.isoformat()
        elif isinstance(value, date):
            payload[key] = value.isoformat()
    return payload


def create_ticket(
    client: TestClient,
    *,
    headers: dict[str, str] | None = None,
    **overrides: object,
) -> Response:
    payload = make_ticket_payload(**overrides)
    request_headers = csrf_headers(client) if headers is None else headers
    return client.post("/api/v1/tickets", json=payload, headers=request_headers)
