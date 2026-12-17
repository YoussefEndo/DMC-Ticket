from __future__ import annotations

import logging
from typing import Protocol

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.errors import (
    AccountDisabledError,
    AuthenticationUnavailableError,
    InvalidCredentialsError,
)
from app.auth.local import LocalAuthenticator
from app.auth.models import AuthenticatedIdentity
from app.models.enums import AuthProvider
from app.models.user import User

logger = logging.getLogger(__name__)


class LdapIdentityProvider(Protocol):
    def authenticate(self, username: str, password: str) -> AuthenticatedIdentity: ...


class AuthService:
    """Select the correct provider and keep local LDAP users synchronized."""

    def __init__(
        self,
        db: Session,
        ldap_authenticator: LdapIdentityProvider | None = None,
    ) -> None:
        self._db = db
        self._ldap = ldap_authenticator
        self._local = LocalAuthenticator()

    def authenticate(self, username: str, password: str) -> User:
        username = username.strip()
        if not username or not password:
            raise InvalidCredentialsError

        user = self._find_user(username)

        if user is None:
            if self._ldap is None:
                self._local.reject_unknown(password)
                raise InvalidCredentialsError
            identity = self._ldap.authenticate(username, password)
            return self._provision_ldap_user(identity)

        if user.auth_provider is AuthProvider.LOCAL:
            self._local.authenticate(user, password)
            return user

        if user.auth_provider is AuthProvider.LDAP:
            if not user.is_active:
                raise AccountDisabledError
            if self._ldap is None:
                raise AuthenticationUnavailableError
            identity = self._ldap.authenticate(user.username, password)
            return self._sync_ldap_user(user, identity)

        raise InvalidCredentialsError

    def revoke_user_sessions(self, user_id: uuid.UUID) -> None:
        """Invalidate every access token issued for the account."""
        self._db.execute(
            update(User)
            .where(User.id == user_id)
            .values(session_version=User.session_version + 1)
        )
        self._db.commit()

    def _find_user(self, username: str) -> User | None:
        users = (
            self._db.execute(
                select(User).where(func.lower(User.username) == username.lower())
            )
            .scalars()
            .all()
        )
        if not users:
            return None
        if len(users) > 1:
            logger.warning("Multiple local users match the same normalized username")
            raise InvalidCredentialsError
        return users[0]

    def _provision_ldap_user(self, identity: AuthenticatedIdentity) -> User:
        if identity.auth_provider is not AuthProvider.LDAP:
            raise InvalidCredentialsError
        if not identity.email:
            logger.warning("LDAP provisioning refused because the mail attribute is missing")
            raise InvalidCredentialsError

        existing = self._find_user(identity.username)
        if existing is not None:
            if existing.auth_provider is not AuthProvider.LDAP:
                raise InvalidCredentialsError
            if not existing.is_active:
                raise AccountDisabledError
            return self._sync_ldap_user(existing, identity)

        user = User(
            username=identity.username,
            full_name=identity.full_name,
            email=identity.email,
            password_hash=None,
            auth_provider=AuthProvider.LDAP,
            role=identity.role,
            is_active=True,
            session_version=0,
        )
        self._db.add(user)
        try:
            self._db.commit()
        except IntegrityError:
            self._db.rollback()
            logger.warning("LDAP provisioning failed because of a local data conflict")
            raise InvalidCredentialsError from None

        return user

    def _sync_ldap_user(
        self,
        user: User,
        identity: AuthenticatedIdentity,
    ) -> User:
        if user.auth_provider is not AuthProvider.LDAP:
            raise InvalidCredentialsError

        if identity.full_name:
            user.full_name = identity.full_name
        if identity.email:
            user.email = identity.email
        user.role = identity.role

        try:
            self._db.commit()
        except IntegrityError:
            self._db.rollback()
            logger.warning("LDAP synchronization failed because of a local data conflict")
            raise InvalidCredentialsError from None

        return user
