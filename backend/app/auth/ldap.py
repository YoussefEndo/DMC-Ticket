"""Active Directory authentication over LDAPS with group-based role mapping."""

from __future__ import annotations

import logging
import re
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Sequence

from ldap3 import SIMPLE, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import (
    LDAPBindError,
    LDAPException,
    LDAPInvalidCredentialsResult,
    LDAPInvalidDnError,
)
from ldap3.utils.conv import escape_filter_chars
from ldap3.utils.dn import parse_dn

from app.auth.errors import (
    AccountDisabledError,
    AuthenticationUnavailableError,
    InvalidCredentialsError,
    LdapConfigurationError,
    MissingRoleGroupError,
    RoleConflictError,
)
from app.auth.models import AuthenticatedIdentity
from app.core.config import PROJECT_ROOT, Settings
from app.models.enums import AuthProvider, Role

logger = logging.getLogger(__name__)

ACCOUNTDISABLE_FLAG = 0x0002
AD_NESTED_GROUP_MATCHING_RULE = "1.2.840.113556.1.4.1941"
_MEMBERSHIP_ATTRIBUTE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
_LDAP_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class LdapConfig:
    server: str
    port: int
    base_dn: str
    bind_dn: str
    bind_password: str
    ca_cert_path: str | None
    group_search_base: str | None
    group_demandeur_dn: str
    group_administrateur_dn: str
    membership_attribute: str
    nested_groups: bool


@dataclass(frozen=True)
class LdapUserRecord:
    distinguished_name: str
    username: str
    full_name: str | None
    email: str | None
    user_account_control: str | int | None
    direct_groups: tuple[str, ...]


def normalize_dn(value: str) -> tuple[tuple[str, str], ...] | None:
    """Return a case-insensitive comparable representation of a DN."""
    try:
        parsed = parse_dn(value, escape=True, strip=True)
    except LDAPInvalidDnError:
        return None
    if not parsed:
        return None
    return tuple((name.strip().lower(), content.strip().casefold()) for name, content, _ in parsed)


def is_ad_account_disabled(user_account_control: str | int | None) -> bool:
    """AD stores the disabled flag in bit 0x2 of userAccountControl."""
    if user_account_control is None:
        return False
    try:
        value = int(user_account_control)
    except (TypeError, ValueError):
        return True
    return bool(value & ACCOUNTDISABLE_FLAG)


def resolve_ldap_role(
    group_dns: Sequence[str],
    demandeur_dn: str | None,
    administrateur_dn: str | None,
) -> Role:
    """Map AD group DNs to exactly one DMC role, failing closed."""
    if not demandeur_dn or not administrateur_dn:
        raise LdapConfigurationError("LDAP role groups are not configured")

    demandeur = normalize_dn(demandeur_dn)
    administrateur = normalize_dn(administrateur_dn)
    if demandeur is None or administrateur is None:
        raise LdapConfigurationError("LDAP role group DN is invalid")
    if demandeur == administrateur:
        raise LdapConfigurationError("LDAP role groups must be different")

    memberships = {
        normalized
        for dn in group_dns
        if (normalized := normalize_dn(dn)) is not None
    }

    in_demandeur = demandeur in memberships
    in_administrateur = administrateur in memberships

    if in_demandeur and in_administrateur:
        raise RoleConflictError
    if in_administrateur:
        return Role.ADMINISTRATEUR
    if in_demandeur:
        return Role.DEMANDEUR
    raise MissingRoleGroupError


class LdapAuthenticator:
    """Authenticate a user against Active Directory using a service bind + user bind."""

    def __init__(self, config: Settings) -> None:
        self._settings = config

    def authenticate(self, username: str, password: str) -> AuthenticatedIdentity:
        if not username or not password:
            raise InvalidCredentialsError

        config = self._validated_config()

        try:
            with self._service_connection(config) as service:
                record = self._find_user(service, config, username)
                if is_ad_account_disabled(record.user_account_control):
                    raise AccountDisabledError

                with self._user_connection(config, record.distinguished_name, password):
                    pass

                groups = set(record.direct_groups)
                if config.nested_groups:
                    groups.update(self._nested_groups(service, config, record.distinguished_name))

                role = resolve_ldap_role(
                    tuple(groups),
                    config.group_demandeur_dn,
                    config.group_administrateur_dn,
                )
        except LDAPException as exc:
            logger.warning("LDAP authentication unavailable (%s)", type(exc).__name__)
            raise AuthenticationUnavailableError from None

        return AuthenticatedIdentity(
            username=record.username or username,
            full_name=record.full_name or record.username or username,
            email=record.email,
            auth_provider=AuthProvider.LDAP,
            role=role,
        )

    def _validated_config(self) -> LdapConfig:
        settings = self._settings
        if not settings.ldap_server:
            raise LdapConfigurationError("LDAP is not configured")
        if not settings.ldap_use_ssl:
            raise LdapConfigurationError("LDAP authentication requires LDAPS")
        if not settings.ldap_base_dn:
            raise LdapConfigurationError("LDAP_BASE_DN is required")
        if not settings.ldap_bind_dn:
            raise LdapConfigurationError("LDAP_BIND_DN is required")
        if not settings.ldap_bind_password:
            raise LdapConfigurationError("LDAP_BIND_PASSWORD is required")
        if not settings.ldap_group_demandeur_dn or not settings.ldap_group_administrateur_dn:
            raise LdapConfigurationError("LDAP role group DNs are required")
        if normalize_dn(settings.ldap_group_demandeur_dn) is None:
            raise LdapConfigurationError("LDAP_GROUP_DEMANDEUR_DN is invalid")
        if normalize_dn(settings.ldap_group_administrateur_dn) is None:
            raise LdapConfigurationError("LDAP_GROUP_ADMINISTRATEUR_DN is invalid")
        if normalize_dn(settings.ldap_base_dn) is None:
            raise LdapConfigurationError("LDAP_BASE_DN is invalid")
        if not _MEMBERSHIP_ATTRIBUTE_PATTERN.fullmatch(
            settings.ldap_group_membership_attribute
        ):
            raise LdapConfigurationError("LDAP group membership attribute is invalid")
        if settings.ldap_nested_groups_enabled and not settings.ldap_group_search_base:
            raise LdapConfigurationError(
                "LDAP_GROUP_SEARCH_BASE is required when nested groups are enabled"
            )
        if settings.ldap_group_search_base and normalize_dn(settings.ldap_group_search_base) is None:
            raise LdapConfigurationError("LDAP_GROUP_SEARCH_BASE is invalid")
        if "/" in settings.ldap_server:
            raise LdapConfigurationError("LDAP_SERVER must be a hostname or IP address")

        ca_cert_path: str | None = None
        if settings.ldap_ca_cert_path:
            candidate = Path(settings.ldap_ca_cert_path)
            if not candidate.is_absolute():
                candidate = PROJECT_ROOT / candidate
            if not candidate.is_file():
                raise LdapConfigurationError("LDAP_CA_CERT_PATH does not point to a file")
            ca_cert_path = str(candidate)

        return LdapConfig(
            server=settings.ldap_server,
            port=settings.ldap_port,
            base_dn=settings.ldap_base_dn,
            bind_dn=settings.ldap_bind_dn,
            bind_password=settings.ldap_bind_password.get_secret_value(),
            ca_cert_path=ca_cert_path,
            group_search_base=settings.ldap_group_search_base,
            group_demandeur_dn=settings.ldap_group_demandeur_dn,
            group_administrateur_dn=settings.ldap_group_administrateur_dn,
            membership_attribute=settings.ldap_group_membership_attribute,
            nested_groups=settings.ldap_nested_groups_enabled,
        )

    def _server(self, config: LdapConfig) -> Server:
        tls = Tls(
            validate=ssl.CERT_REQUIRED,
            ca_certs_file=config.ca_cert_path,
            sni=config.server,
        )
        return Server(
            host=config.server,
            port=config.port,
            use_ssl=True,
            tls=tls,
            get_info=None,
            connect_timeout=_LDAP_TIMEOUT_SECONDS,
        )

    @contextmanager
    def _service_connection(self, config: LdapConfig) -> Iterator[Connection]:
        with self._connection(
            config,
            user=config.bind_dn,
            password=config.bind_password,
            invalid_credentials_are_auth_failure=False,
        ) as connection:
            yield connection

    @contextmanager
    def _user_connection(
        self,
        config: LdapConfig,
        user_dn: str,
        password: str,
    ) -> Iterator[Connection]:
        with self._connection(
            config,
            user=user_dn,
            password=password,
            invalid_credentials_are_auth_failure=True,
        ) as connection:
            yield connection

    @contextmanager
    def _connection(
        self,
        config: LdapConfig,
        *,
        user: str,
        password: str,
        invalid_credentials_are_auth_failure: bool,
    ) -> Iterator[Connection]:
        connection: Connection | None = None
        try:
            connection = Connection(
                self._server(config),
                user=user,
                password=password,
                authentication=SIMPLE,
                auto_bind=True,
                receive_timeout=_LDAP_TIMEOUT_SECONDS,
                raise_exceptions=False,
            )
            yield connection
        except (LDAPBindError, LDAPInvalidCredentialsResult):
            if invalid_credentials_are_auth_failure:
                raise InvalidCredentialsError from None
            logger.warning("LDAP service bind rejected")
            raise AuthenticationUnavailableError from None
        finally:
            if connection is not None:
                try:
                    connection.unbind()
                except LDAPException:
                    pass

    def _find_user(
        self,
        connection: Connection,
        config: LdapConfig,
        username: str,
    ) -> LdapUserRecord:
        search_filter = (
            f"(&(objectClass=user)(sAMAccountName={escape_filter_chars(username)}))"
        )
        attributes = [
            "sAMAccountName",
            "displayName",
            "cn",
            "mail",
            "userAccountControl",
            config.membership_attribute,
        ]
        if not connection.search(
            search_base=config.base_dn,
            search_filter=search_filter,
            search_scope=SUBTREE,
            attributes=attributes,
        ):
            raise AuthenticationUnavailableError("LDAP user search failed")

        entries = list(connection.entries)
        if len(entries) != 1:
            raise InvalidCredentialsError

        entry = entries[0]
        attributes_by_name = {
            name.lower(): values
            for name, values in entry.entry_attributes_as_dict.items()
        }

        def values_for(name: str) -> list[str]:
            return [
                str(value)
                for value in attributes_by_name.get(name.lower(), [])
                if value is not None and str(value).strip()
            ]

        direct_groups = tuple(values_for(config.membership_attribute))
        uac_values = values_for("userAccountControl")

        return LdapUserRecord(
            distinguished_name=entry.entry_dn,
            username=(values_for("sAMAccountName") or [username])[0],
            full_name=(values_for("displayName") or values_for("cn") or [None])[0],
            email=(values_for("mail") or [None])[0],
            user_account_control=uac_values[0] if uac_values else None,
            direct_groups=direct_groups,
        )

    def _nested_groups(
        self,
        connection: Connection,
        config: LdapConfig,
        user_dn: str,
    ) -> set[str]:
        if not config.group_search_base:
            raise LdapConfigurationError("LDAP group search base is not configured")
        search_filter = (
            "(&(objectClass=group)"
            f"(member:{AD_NESTED_GROUP_MATCHING_RULE}:={escape_filter_chars(user_dn)}))"
        )
        if not connection.search(
            search_base=config.group_search_base,
            search_filter=search_filter,
            search_scope=SUBTREE,
            attributes=["distinguishedName"],
        ):
            raise AuthenticationUnavailableError("LDAP nested group search failed")
        return {entry.entry_dn for entry in connection.entries}
