from datetime import UTC, datetime, timedelta

from collections.abc import Generator

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.responses import Response

from app.api.deps import require_role
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    ACCESS_TOKEN_COOKIE,
    CSRF_TOKEN_COOKIE,
    TOKEN_AUDIENCE,
    TOKEN_ISSUER,
    create_access_token,
    decode_access_token,
    set_auth_cookies,
)
from app.models.enums import Role
from app.models.user import User
from sqlalchemy.orm import Session
from tests.auth_helpers import make_local_user


def _token_for(
    user: User,
    *,
    expires_delta: timedelta = timedelta(minutes=5),
    secret: str | None = None,
    algorithm: str | None = None,
    remove_claims: tuple[str, ...] = (),
    session_version: int | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": str(user.id),
        "sv": user.session_version if session_version is None else session_version,
        "jti": "test-token-id",
        "iat": now,
        "exp": now + expires_delta,
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
    }
    for claim in remove_claims:
        payload.pop(claim, None)
    return jwt.encode(
        payload,
        secret or settings.jwt_secret_key.get_secret_value(),
        algorithm=algorithm or settings.jwt_algorithm,
    )


def _set_access_cookie(client: TestClient, token: str) -> None:
    client.cookies.clear()
    client.cookies.set(ACCESS_TOKEN_COOKIE, token)


def test_unauthenticated_and_malformed_tokens_are_rejected(api_client: TestClient) -> None:
    assert api_client.get("/api/v1/auth/me").status_code == 401

    _set_access_cookie(api_client, "not-a-jwt")
    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_expired_token_is_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token = _token_for(user, expires_delta=timedelta(seconds=-1))
    _set_access_cookie(api_client, token)

    response = api_client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["detail"] == "Non authentifié."


def test_token_with_wrong_signature_is_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token = _token_for(user, secret="x" * 64)
    _set_access_cookie(api_client, token)

    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_token_with_wrong_algorithm_is_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token = _token_for(user, algorithm="HS512")
    _set_access_cookie(api_client, token)

    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_token_missing_required_claim_is_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token = _token_for(user, remove_claims=("sv",))
    _set_access_cookie(api_client, token)

    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_stale_session_version_is_rejected(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token = _token_for(user, session_version=user.session_version + 1)
    _set_access_cookie(api_client, token)

    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_disabled_user_is_rejected_even_with_valid_token(
    api_client: TestClient,
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token = _token_for(user)
    _set_access_cookie(api_client, token)
    assert api_client.get("/api/v1/auth/me").status_code == 200

    user.is_active = False
    db_session.flush()

    assert api_client.get("/api/v1/auth/me").status_code == 401


def test_role_dependency_is_enforced_server_side(db_session: Session) -> None:
    demandeur = make_local_user(db_session)
    admin = make_local_user(
        db_session,
        username="admin",
        email="admin@dmc.local",
        role=Role.ADMINISTRATEUR,
    )
    db_session.flush()

    probe = FastAPI()

    @probe.get("/probe")
    def probe_endpoint(
        current_user: User = Depends(require_role(Role.ADMINISTRATEUR)),
    ) -> dict[str, str]:
        return {"username": current_user.username}

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    probe.dependency_overrides[get_db] = override_get_db

    with TestClient(probe) as client:
        unauthenticated = client.get("/probe")
        assert unauthenticated.status_code == 401

        _set_access_cookie(client, create_access_token(demandeur)[0])
        forbidden = client.get("/probe")
        assert forbidden.status_code == 403
        assert forbidden.json()["detail"] == "Accès refusé."

        _set_access_cookie(client, create_access_token(admin)[0])
        allowed = client.get("/probe")
        assert allowed.status_code == 200
        assert allowed.json() == {"username": "admin"}


def test_access_token_has_explicit_algorithm_and_claims(
    db_session: Session,
) -> None:
    user = make_local_user(db_session)
    db_session.flush()

    token, expires_at = create_access_token(user)

    header = jwt.get_unverified_header(token)
    claims = decode_access_token(token)

    assert header["alg"] == settings.jwt_algorithm
    assert claims.user_id == user.id
    assert claims.session_version == user.session_version
    assert int(claims.expires_at.timestamp()) == int(expires_at.timestamp())


def test_production_cookies_are_secure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")

    response = Response()
    set_auth_cookies(response, "access-token", "csrf-token")

    cookies = response.headers.getlist("set-cookie")
    assert len(cookies) == 2
    assert all("secure" in cookie.lower() for cookie in cookies)
    assert all("samesite=lax" in cookie.lower() for cookie in cookies)

    access_cookie = next(cookie for cookie in cookies if cookie.startswith(ACCESS_TOKEN_COOKIE))
    csrf_cookie = next(cookie for cookie in cookies if cookie.startswith(CSRF_TOKEN_COOKIE))
    assert "httponly" in access_cookie.lower()
    assert "httponly" not in csrf_cookie.lower()
