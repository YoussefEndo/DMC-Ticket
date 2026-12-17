from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.errors import (
    AccountDisabledError,
    AuthenticationUnavailableError,
    InvalidCredentialsError,
    LdapConfigurationError,
    MissingRoleGroupError,
    RoleConflictError,
)
from app.auth.ldap import (
    LdapAuthenticator,
    is_ad_account_disabled,
    normalize_dn,
    resolve_ldap_role,
)
from app.core.config import settings
from app.models.enums import AuthProvider, Role
from app.models.user import User
from tests.auth_helpers import (
    ADMINISTRATEUR_GROUP_DN,
    DEMANDEUR_GROUP_DN,
    FakeLdapAuthenticator,
    LOCAL_PASSWORD,
    login,
    make_local_user,
)
from tests.factories import make_user


def configure_ldap(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> None:
    values: dict[str, object] = {
        "ldap_server": "dc01.corp.example",
        "ldap_port": 636,
        "ldap_base_dn": "DC=corp,DC=example,DC=com",
        "ldap_bind_dn": "CN=svc-dmc,OU=Services,DC=corp,DC=example,DC=com",
        "ldap_bind_password": SecretStr("service-account-secret"),
        "ldap_use_ssl": True,
        "ldap_ca_cert_path": None,
        "ldap_group_search_base": "OU=Groupes,DC=corp,DC=example,DC=com",
        "ldap_group_demandeur_dn": DEMANDEUR_GROUP_DN,
        "ldap_group_administrateur_dn": ADMINISTRATEUR_GROUP_DN,
        "ldap_group_membership_attribute": "memberOf",
        "ldap_nested_groups_enabled": False,
    }
    values.update(overrides)
    for name, value in values.items():
        monkeypatch.setattr(settings, name, value)


def test_resolve_ldap_role_maps_full_group_dns() -> None:
    assert (
        resolve_ldap_role(
            [ADMINISTRATEUR_GROUP_DN],
            DEMANDEUR_GROUP_DN,
            ADMINISTRATEUR_GROUP_DN,
        )
        is Role.ADMINISTRATEUR
    )
    assert (
        resolve_ldap_role(
            [DEMANDEUR_GROUP_DN.lower()],
            DEMANDEUR_GROUP_DN,
            ADMINISTRATEUR_GROUP_DN,
        )
        is Role.DEMANDEUR
    )


def test_resolve_ldap_role_fails_closed() -> None:
    with pytest.raises(MissingRoleGroupError):
        resolve_ldap_role(
            ["CN=Autre groupe,OU=Groupes,DC=corp,DC=example,DC=com"],
            DEMANDEUR_GROUP_DN,
            ADMINISTRATEUR_GROUP_DN,
        )

    with pytest.raises(RoleConflictError):
        resolve_ldap_role(
            [DEMANDEUR_GROUP_DN, ADMINISTRATEUR_GROUP_DN],
            DEMANDEUR_GROUP_DN,
            ADMINISTRATEUR_GROUP_DN,
        )

    with pytest.raises(LdapConfigurationError):
        resolve_ldap_role(
            [DEMANDEUR_GROUP_DN],
            DEMANDEUR_GROUP_DN,
            DEMANDEUR_GROUP_DN,
        )


def test_normalize_dn_is_case_insensitive() -> None:
    assert normalize_dn(DEMANDEUR_GROUP_DN) == normalize_dn(DEMANDEUR_GROUP_DN.lower())


def test_ad_account_control_disable_flag() -> None:
    assert is_ad_account_disabled(0x0002) is True
    assert is_ad_account_disabled("514") is True
    assert is_ad_account_disabled(0x0200) is False
    assert is_ad_account_disabled("512") is False
    assert is_ad_account_disabled(None) is False
    assert is_ad_account_disabled("unexpected") is True


def test_empty_ldap_password_is_rejected_without_connecting() -> None:
    with pytest.raises(InvalidCredentialsError):
        LdapAuthenticator(settings).authenticate("jdoe", "")


def test_ldap_requires_ldaps(monkeypatch: pytest.MonkeyPatch) -> None:
    configure_ldap(monkeypatch, ldap_use_ssl=False)

    with pytest.raises(LdapConfigurationError):
        LdapAuthenticator(settings).authenticate("jdoe", "secret")


def test_incomplete_ldap_configuration_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_ldap(monkeypatch, ldap_base_dn=None)

    with pytest.raises(LdapConfigurationError):
        LdapAuthenticator(settings).authenticate("jdoe", "secret")


def test_nested_groups_require_a_group_search_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_ldap(
        monkeypatch,
        ldap_nested_groups_enabled=True,
        ldap_group_search_base=None,
    )

    with pytest.raises(LdapConfigurationError):
        LdapAuthenticator(settings).authenticate("jdoe", "secret")


def test_missing_ldap_ca_certificate_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_ldap(monkeypatch, ldap_ca_cert_path="/nonexistent/dmc-ca.pem")

    with pytest.raises(LdapConfigurationError):
        LdapAuthenticator(settings).authenticate("jdoe", "secret")


def test_nested_group_search_uses_the_ad_matching_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_ldap(monkeypatch, ldap_nested_groups_enabled=True)
    authenticator = LdapAuthenticator(settings)
    config = authenticator._validated_config()

    class StubConnection:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []
            self.entries = [type("Entry", (), {"entry_dn": ADMINISTRATEUR_GROUP_DN})()]

        def search(self, **kwargs: object) -> bool:
            self.calls.append(kwargs)
            return True

    connection = StubConnection()
    groups = authenticator._nested_groups(
        connection,  # type: ignore[arg-type]
        config,
        "CN=John Doe,OU=Utilisateurs,DC=corp,DC=example,DC=com",
    )

    assert groups == {ADMINISTRATEUR_GROUP_DN}
    search_filter = str(connection.calls[0]["search_filter"])
    assert "1.2.840.113556.1.4.1941" in search_filter
    assert connection.calls[0]["search_base"] == config.group_search_base


def test_ldap_login_provisions_local_directory_user(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(groups=(ADMINISTRATEUR_GROUP_DN,))
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 200
    assert response.json()["user"]["role"] == Role.ADMINISTRATEUR.value
    assert response.json()["user"]["auth_provider"] == AuthProvider.LDAP.value
    assert fake.calls == [("jdoe", "ad-password")]

    db_session.expire_all()
    user = db_session.execute(select(User).where(User.username == "jdoe")).scalar_one()
    assert user.role is Role.ADMINISTRATEUR
    assert user.auth_provider is AuthProvider.LDAP
    assert user.password_hash is None
    assert user.email == "annuaire@dmc.local"
    assert user.full_name == "Utilisateur Annuaire"


def test_ldap_demandeur_group_maps_to_demandeur_role(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(groups=(DEMANDEUR_GROUP_DN,))
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 200
    assert response.json()["user"]["role"] == Role.DEMANDEUR.value


def test_ldap_login_missing_group_is_denied(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(groups=("CN=Autre,OU=Groupes,DC=corp,DC=example,DC=com",))
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiants invalides."
    assert db_session.execute(select(User).where(User.username == "jdoe")).first() is None


def test_ldap_login_conflicting_groups_is_denied(
    api_client: TestClient,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(groups=(DEMANDEUR_GROUP_DN, ADMINISTRATEUR_GROUP_DN))
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiants invalides."


def test_disabled_ad_account_is_denied(
    api_client: TestClient,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(error=AccountDisabledError())
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiants invalides."


def test_ldap_outage_fails_closed(
    api_client: TestClient,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(error=AuthenticationUnavailableError())
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 503
    assert "indisponible" in response.json()["detail"].lower()


def test_existing_ldap_user_is_synchronized_on_login(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    user = make_user(
        db_session,
        username="jdoe",
        email="old@dmc.local",
        full_name="Ancien Nom",
        password_hash=None,
        auth_provider=AuthProvider.LDAP,
        role=Role.DEMANDEUR,
    )
    db_session.flush()

    fake = FakeLdapAuthenticator(
        groups=(ADMINISTRATEUR_GROUP_DN,),
        full_name="John Doe",
        email="john.doe@dmc.local",
    )
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 200
    db_session.expire_all()
    refreshed = db_session.get(User, user.id)
    assert refreshed is not None
    assert refreshed.role is Role.ADMINISTRATEUR
    assert refreshed.full_name == "John Doe"
    assert refreshed.email == "john.doe@dmc.local"
    assert refreshed.password_hash is None


def test_local_accounts_are_never_authenticated_or_overwritten_by_ldap(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    user = make_local_user(db_session, username="jdoe", email="jdoe@dmc.local")
    db_session.flush()

    fake = FakeLdapAuthenticator(groups=(ADMINISTRATEUR_GROUP_DN,))
    override_ldap(fake)  # type: ignore[operator]

    wrong_password = login(api_client, username="jdoe", password="ad-password")
    assert wrong_password.status_code == 401
    assert fake.calls == []

    success = login(api_client, username="jdoe", password=LOCAL_PASSWORD)
    assert success.status_code == 200
    assert success.json()["user"]["role"] == Role.DEMANDEUR.value
    assert fake.calls == []

    db_session.expire_all()
    refreshed = db_session.get(User, user.id)
    assert refreshed is not None
    assert refreshed.role is Role.DEMANDEUR
    assert refreshed.auth_provider is AuthProvider.LOCAL
    assert refreshed.password_hash is not None


def test_disabled_local_directory_account_is_denied(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    make_user(
        db_session,
        username="jdoe",
        email="jdoe@dmc.local",
        password_hash=None,
        auth_provider=AuthProvider.LDAP,
        is_active=False,
    )
    db_session.flush()

    fake = FakeLdapAuthenticator(groups=(ADMINISTRATEUR_GROUP_DN,))
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 401
    assert fake.calls == []


def test_ldap_user_without_mail_cannot_be_provisioned(
    api_client: TestClient,
    db_session: Session,
    override_ldap: Callable[[object], None],
) -> None:
    fake = FakeLdapAuthenticator(groups=(ADMINISTRATEUR_GROUP_DN,), email=None)
    override_ldap(fake)  # type: ignore[operator]

    response = login(api_client, username="jdoe", password="ad-password")

    assert response.status_code == 401
    assert db_session.execute(select(User).where(User.username == "jdoe")).first() is None
