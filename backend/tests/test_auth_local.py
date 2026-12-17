from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import ACCESS_TOKEN_COOKIE, CSRF_TOKEN_COOKIE
from app.models.enums import Role
from app.models.user import User
from tests.auth_helpers import (
    LOCAL_PASSWORD,
    access_token,
    cookie_header,
    login,
    logout,
    make_local_user,
)


def test_local_login_success_sets_secure_cookies(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    response = login(api_client)

    assert response.status_code == 200
    payload = response.json()
    assert payload["user"] == {
        "id": str(user.id),
        "username": "demandeur",
        "full_name": "Demandeur Test",
        "email": "demandeur@dmc.local",
        "role": "DEMANDEUR",
        "auth_provider": "LOCAL",
    }
    assert payload["csrf_token"] == api_client.cookies.get(CSRF_TOKEN_COOKIE)
    assert access_token(api_client)

    access_cookie = cookie_header(response, ACCESS_TOKEN_COOKIE).lower()
    csrf_cookie = cookie_header(response, CSRF_TOKEN_COOKIE).lower()
    assert "httponly" in access_cookie
    assert "samesite=lax" in access_cookie
    assert "path=/" in access_cookie
    assert "httponly" not in csrf_cookie

    me_response = api_client.get("/api/v1/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["username"] == "demandeur"
    assert "password_hash" not in me_response.text


def test_local_login_accepts_username_case_insensitively(
    api_client: TestClient,
    db_session: Session,
) -> None:
    make_local_user(db_session)
    db_session.flush()

    response = login(api_client, username="Demandeur")

    assert response.status_code == 200
    assert response.json()["user"]["username"] == "demandeur"


def test_local_login_ignores_frontend_role_claim(
    api_client: TestClient,
    db_session: Session,
) -> None:
    make_local_user(db_session)
    db_session.flush()

    response = api_client.post(
        "/api/v1/auth/login",
        json={
            "username": "demandeur",
            "password": LOCAL_PASSWORD,
            "role": "ADMINISTRATEUR",
        },
    )

    assert response.status_code == 200
    assert response.json()["user"]["role"] == Role.DEMANDEUR.value


def test_local_admin_role_comes_from_database(
    api_client: TestClient,
    db_session: Session,
) -> None:
    make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
        full_name="Administrateur Test",
    )
    db_session.flush()

    response = login(api_client, username="admin")

    assert response.status_code == 200
    assert response.json()["user"]["role"] == Role.ADMINISTRATEUR.value


def test_local_login_failures_are_generic(
    api_client: TestClient,
    db_session: Session,
) -> None:
    make_local_user(db_session)
    db_session.flush()

    wrong_password = login(api_client, password="wrong-password")
    unknown_user = login(api_client, username="inconnu")
    disabled_user = make_local_user(
        db_session,
        username="desactive",
        email="desactive@dmc.local",
        is_active=False,
    )
    db_session.flush()
    disabled_login = login(api_client, username=disabled_user.username)

    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert disabled_login.status_code == 401
    assert wrong_password.json()["detail"] == "Identifiants invalides."
    assert unknown_user.json() == wrong_password.json()
    assert disabled_login.json() == wrong_password.json()
    assert "desactive" not in disabled_login.text


def test_logout_revokes_access_token_and_clears_cookies(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    login_response = login(api_client)
    assert login_response.status_code == 200
    old_token = access_token(api_client)
    csrf_token = login_response.json()["csrf_token"]

    logout_response = logout(api_client, csrf_token)

    assert logout_response.status_code == 204
    assert api_client.cookies.get(ACCESS_TOKEN_COOKIE) is None
    assert api_client.cookies.get(CSRF_TOKEN_COOKIE) is None
    assert api_client.get("/api/v1/auth/me").status_code == 401

    api_client.cookies.set(ACCESS_TOKEN_COOKIE, old_token)
    replay = api_client.get("/api/v1/auth/me")
    assert replay.status_code == 401

    db_session.expire_all()
    refreshed = db_session.get(User, user.id)
    assert refreshed is not None
    assert refreshed.session_version == 1


def test_logout_requires_matching_csrf_token(
    api_client: TestClient,
    db_session: Session,
) -> None:
    make_local_user(db_session)
    db_session.flush()
    login_response = login(api_client)
    assert login_response.status_code == 200
    csrf_token = login_response.json()["csrf_token"]

    missing = logout(api_client, "")
    assert missing.status_code == 403

    wrong = logout(api_client, "not-the-csrf-token")
    assert wrong.status_code == 403

    assert api_client.get("/api/v1/auth/me").status_code == 200

    accepted = logout(api_client, csrf_token)
    assert accepted.status_code == 204


def test_login_rejects_untrusted_origin(
    api_client: TestClient,
    db_session: Session,
) -> None:
    make_local_user(db_session)
    db_session.flush()

    response = login(api_client, origin="https://attacker.example")

    assert response.status_code == 403
    assert api_client.cookies.get(ACCESS_TOKEN_COOKIE) is None

    accepted = login(api_client, origin="http://localhost:3000")
    assert accepted.status_code == 200

