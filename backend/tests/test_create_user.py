import pytest
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.db.create_user import create_local_user
from app.models.enums import AuthProvider, Role


def test_create_local_user_hashes_password(db_session: Session) -> None:
    user = create_local_user(
        db_session,
        username="admin.local",
        email="admin.local@dmc.local",
        full_name="Administrateur Local",
        role=Role.ADMINISTRATEUR,
        password="A-long-local-password-2026",
    )

    assert user.auth_provider is AuthProvider.LOCAL
    assert user.role is Role.ADMINISTRATEUR
    assert user.is_active is True
    assert user.password_hash is not None
    assert user.password_hash.startswith("$argon2id$")
    assert user.password_hash != "A-long-local-password-2026"
    assert verify_password("A-long-local-password-2026", user.password_hash) is True


def test_create_local_user_rejects_duplicates_and_short_passwords(
    db_session: Session,
) -> None:
    create_local_user(
        db_session,
        username="demandeur.local",
        email="demandeur.local@dmc.local",
        full_name="Demandeur Local",
        role=Role.DEMANDEUR,
        password="A-long-local-password-2026",
    )

    with pytest.raises(ValueError, match="nom d'utilisateur"):
        create_local_user(
            db_session,
            username="DEMANDEUR.LOCAL",
            email="autre@dmc.local",
            full_name="Doublon",
            role=Role.DEMANDEUR,
            password="A-long-local-password-2026",
        )

    with pytest.raises(ValueError, match="email"):
        create_local_user(
            db_session,
            username="autre.local",
            email="DEMANDEUR.LOCAL@dmc.local",
            full_name="Doublon",
            role=Role.DEMANDEUR,
            password="A-long-local-password-2026",
        )

    with pytest.raises(ValueError, match="12"):
        create_local_user(
            db_session,
            username="court.local",
            email="court.local@dmc.local",
            full_name="Mot de passe court",
            role=Role.DEMANDEUR,
            password="short",
        )
