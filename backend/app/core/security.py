"""Password, token, cookie and CSRF primitives for DMC authentication."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Response

from app.core.config import settings
from app.models.user import User

ACCESS_TOKEN_COOKIE = "dmc_access_token"
CSRF_TOKEN_COOKIE = "dmc_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"

TOKEN_ISSUER = "dmc-ticket-management"
TOKEN_AUDIENCE = "dmc-api"

_password_hasher = PasswordHasher()
# A real Argon2 hash used to equalize the cost of unknown-account logins.
_DUMMY_PASSWORD_HASH = _password_hasher.hash(secrets.token_urlsafe(32))


class TokenError(Exception):
    """An access token is missing, malformed, expired or no longer valid."""


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    session_version: int
    token_id: str
    expires_at: datetime


def hash_password(password: str) -> str:
    if not password:
        raise ValueError("Password must not be empty")
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Burn the same Argon2 cost when no local account matches."""
    try:
        _password_hasher.verify(_DUMMY_PASSWORD_HASH, password)
    except (VerificationError, InvalidHashError):
        pass


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_tokens_match(cookie_value: str | None, header_value: str | None) -> bool:
    if not cookie_value or not header_value:
        return False
    return secrets.compare_digest(cookie_value.encode("utf-8"), header_value.encode("utf-8"))


def origin_is_allowed(origin: str | None) -> bool:
    if not origin:
        return True
    normalized = origin.rstrip("/")
    allowed = {value.rstrip("/") for value in settings.cors_origins}
    return normalized in allowed


def create_access_token(user: User) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": str(user.id),
        "sv": user.session_version,
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": expires_at,
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_at


def decode_access_token(token: str) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            audience=TOKEN_AUDIENCE,
            issuer=TOKEN_ISSUER,
            options={
                "require": ["sub", "sv", "jti", "iat", "exp", "iss", "aud"],
                "verify_exp": True,
                "verify_iat": True,
                "verify_aud": True,
                "verify_iss": True,
            },
        )
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid access token") from exc

    subject = payload.get("sub")
    session_version = payload.get("sv")
    token_id = payload.get("jti")
    expires_at = payload.get("exp")

    if not isinstance(subject, str):
        raise TokenError("Invalid subject")
    if isinstance(session_version, bool) or not isinstance(session_version, int):
        raise TokenError("Invalid session version")
    if not isinstance(token_id, str) or not token_id:
        raise TokenError("Invalid token id")
    if not isinstance(expires_at, (int, float)):
        raise TokenError("Invalid expiry")

    try:
        user_id = uuid.UUID(subject)
    except ValueError as exc:
        raise TokenError("Invalid subject") from exc

    return AccessTokenClaims(
        user_id=user_id,
        session_version=session_version,
        token_id=token_id,
        expires_at=datetime.fromtimestamp(expires_at, UTC),
    )


def _cookie_options(*, httponly: bool) -> dict[str, object]:
    return {
        "max_age": settings.access_token_expire_minutes * 60,
        "path": "/",
        "secure": settings.is_production,
        "httponly": httponly,
        "samesite": settings.cookie_samesite,
    }


def set_auth_cookies(response: Response, access_token: str, csrf_token: str) -> None:
    response.set_cookie(
        ACCESS_TOKEN_COOKIE,
        access_token,
        **_cookie_options(httponly=True),
    )
    response.set_cookie(
        CSRF_TOKEN_COOKIE,
        csrf_token,
        **_cookie_options(httponly=False),
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(
        ACCESS_TOKEN_COOKIE,
        path="/",
        secure=settings.is_production,
        httponly=True,
        samesite=settings.cookie_samesite,
    )
    response.delete_cookie(
        CSRF_TOKEN_COOKIE,
        path="/",
        secure=settings.is_production,
        httponly=False,
        samesite=settings.cookie_samesite,
    )
