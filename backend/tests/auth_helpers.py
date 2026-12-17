from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.auth.errors import AuthenticationError
from app.auth.ldap import resolve_ldap_role
from app.auth.models import AuthenticatedIdentity
from app.core.security import (
    ACCESS_TOKEN_COOKIE,
    CSRF_HEADER_NAME,
    CSRF_TOKEN_COOKIE,
    hash_password,
)
from app.models.enums import AuthProvider, Role
from app.models.user import User
from tests.factories import make_user

LOCAL_PASSWORD = "Correct-Horse-Battery-Staple-2026"
DEMANDEUR_GROUP_DN = "CN=DMC Demandeurs,OU=Groupes,DC=corp,DC=example,DC=com"
ADMINISTRATEUR_GROUP_DN = "CN=DMC Administrateurs,OU=Groupes,DC=corp,DC=example,DC=com"


def make_local_user(
    session: Session,
    *,
    username: str = "demandeur",
    email: str = "demandeur@dmc.local",
    password: str = LOCAL_PASSWORD,
    role: Role = Role.DEMANDEUR,
    is_active: bool = True,
    full_name: str = "Demandeur Test",
) -> User:
    return make_user(
        session,
        username=username,
        email=email,
        full_name=full_name,
        role=role,
        is_active=is_active,
        password_hash=hash_password(password),
    )


def login(
    client: TestClient,
    *,
    username: str = "demandeur",
    password: str = LOCAL_PASSWORD,
    origin: str | None = "http://localhost:3000",
) -> Response:
    headers = {"Origin": origin} if origin else {}
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers=headers,
    )


def logout(client: TestClient, csrf_token: str | None = None) -> Response:
    token = csrf_token if csrf_token is not None else client.cookies.get(CSRF_TOKEN_COOKIE)
    headers = {CSRF_HEADER_NAME: token} if token is not None else {}
    return client.post("/api/v1/auth/logout", headers=headers)


def cookie_header(response: Response, name: str) -> str:
    return next(
        value
        for value in response.headers.get_list("set-cookie")
        if value.startswith(f"{name}=")
    )


def access_token(client: TestClient) -> str:
    token = client.cookies.get(ACCESS_TOKEN_COOKIE)
    assert token is not None
    return token


class FakeLdapAuthenticator:
    """Mocked directory boundary; never opens a network connection."""

    def __init__(
        self,
        *,
        groups: tuple[str, ...] = (ADMINISTRATEUR_GROUP_DN,),
        username: str | None = None,
        full_name: str = "Utilisateur Annuaire",
        email: str | None = "annuaire@dmc.local",
        error: AuthenticationError | None = None,
        demandeur_dn: str = DEMANDEUR_GROUP_DN,
        administrateur_dn: str = ADMINISTRATEUR_GROUP_DN,
    ) -> None:
        self.groups = groups
        self.username = username
        self.full_name = full_name
        self.email = email
        self.error = error
        self.demandeur_dn = demandeur_dn
        self.administrateur_dn = administrateur_dn
        self.calls: list[tuple[str, str]] = []

    def authenticate(self, username: str, password: str) -> AuthenticatedIdentity:
        self.calls.append((username, password))
        if self.error is not None:
            raise self.error
        role = resolve_ldap_role(
            self.groups,
            self.demandeur_dn,
            self.administrateur_dn,
        )
        return AuthenticatedIdentity(
            username=self.username or username,
            full_name=self.full_name,
            email=self.email,
            auth_provider=AuthProvider.LDAP,
            role=role,
        )
