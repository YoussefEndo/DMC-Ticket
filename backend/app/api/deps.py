from collections.abc import Callable
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.ldap import LdapAuthenticator
from app.auth.service import AuthService, LdapIdentityProvider
from app.core.config import settings
from app.core.database import get_db
from app.services.ticket_service import TicketService
from app.core.security import (
    ACCESS_TOKEN_COOKIE,
    CSRF_HEADER_NAME,
    CSRF_TOKEN_COOKIE,
    TokenError,
    csrf_tokens_match,
    decode_access_token,
    origin_is_allowed,
)
from app.models.enums import Role
from app.models.user import User


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Non authentifié.",
    )


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    token = request.cookies.get(ACCESS_TOKEN_COOKIE)
    if not token:
        raise unauthorized()

    try:
        claims = decode_access_token(token)
    except TokenError:
        raise unauthorized() from None

    user = db.get(User, claims.user_id, populate_existing=True)
    if (
        user is None
        or not user.is_active
        or user.session_version != claims.session_version
    ):
        raise unauthorized()

    return user


def require_role(*allowed_roles: Role) -> Callable[..., User]:
    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès refusé.",
            )
        return current_user

    return dependency


def require_csrf(request: Request) -> None:
    cookie_value = request.cookies.get(CSRF_TOKEN_COOKIE)
    header_value = request.headers.get(CSRF_HEADER_NAME)
    if not csrf_tokens_match(cookie_value, header_value):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requête rejetée.",
        )


def verify_request_origin(request: Request) -> None:
    if not origin_is_allowed(request.headers.get("origin")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origine de la requête refusée.",
        )


@lru_cache
def get_ldap_authenticator() -> LdapAuthenticator | None:
    if not settings.ldap_enabled:
        return None
    return LdapAuthenticator(settings)


def get_auth_service(
    db: Session = Depends(get_db),
    ldap_authenticator: LdapIdentityProvider | None = Depends(get_ldap_authenticator),
) -> AuthService:
    return AuthService(db, ldap_authenticator)


def get_ticket_service(db: Session = Depends(get_db)) -> TicketService:
    return TicketService(db, settings=settings)
