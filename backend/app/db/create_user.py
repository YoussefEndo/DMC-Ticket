"""Create a PostgreSQL-managed local DMC account without storing a clear password."""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.enums import AuthProvider, Role
from app.models.user import User

MIN_PASSWORD_LENGTH = 12


def create_local_user(
    session: Session,
    *,
    username: str,
    email: str,
    full_name: str,
    role: Role,
    password: str,
) -> User:
    username = username.strip()
    email = email.strip()
    full_name = full_name.strip()

    if not username or not email or not full_name:
        raise ValueError("Le nom d'utilisateur, l'email et le nom complet sont requis.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères."
        )
    if session.execute(
        select(User.id).where(func.lower(User.username) == username.lower())
    ).first():
        raise ValueError("Ce nom d'utilisateur existe déjà.")
    if session.execute(
        select(User.id).where(func.lower(User.email) == email.lower())
    ).first():
        raise ValueError("Cette adresse email existe déjà.")

    user = User(
        full_name=full_name,
        username=username,
        email=email,
        password_hash=hash_password(password),
        auth_provider=AuthProvider.LOCAL,
        role=role,
        is_active=True,
        session_version=0,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ValueError("Ce compte entre en conflit avec un compte existant.") from None
    return user


def main() -> None:
    parser = argparse.ArgumentParser(description="Créer un compte local DMC.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", required=True)
    parser.add_argument(
        "--role",
        choices=[role.value for role in Role],
        default=Role.DEMANDEUR.value,
        help="Rôle local (DEMANDEUR par défaut).",
    )
    args = parser.parse_args()

    password = getpass.getpass("Mot de passe : ")
    confirmation = getpass.getpass("Confirmer le mot de passe : ")
    if password != confirmation:
        print("Les mots de passe ne correspondent pas.", file=sys.stderr)
        raise SystemExit(1)

    with SessionLocal() as session:
        try:
            user = create_local_user(
                session,
                username=args.username,
                email=args.email,
                full_name=args.full_name,
                role=Role(args.role),
                password=password,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from None

    print(f"Compte local créé : {user.username} ({user.role.value})")


if __name__ == "__main__":
    main()
