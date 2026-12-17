from datetime import date

from sqlalchemy.orm import Session

from app.models import (
    Attachment,
    AuthProvider,
    Category,
    ProductionLine,
    Role,
    Ticket,
    User,
)


def make_user(
    session: Session,
    *,
    username: str = "demandeur",
    email: str = "demandeur@dmc.local",
    full_name: str = "Demandeur Test",
    role: Role = Role.DEMANDEUR,
    **overrides: object,
) -> User:
    values: dict[str, object] = {
        "full_name": full_name,
        "username": username,
        "email": email,
        "password_hash": "test-password-hash",
        "auth_provider": AuthProvider.LOCAL,
        "role": role,
        "is_active": True,
    }
    values.update(overrides)
    user = User(**values)
    session.add(user)
    return user


def make_category(
    session: Session,
    *,
    name: str = "Déclaration erronée",
    **overrides: object,
) -> Category:
    values: dict[str, object] = {"name": name, "is_active": True}
    values.update(overrides)
    category = Category(**values)
    session.add(category)
    return category


def make_production_line(
    session: Session,
    *,
    name: str = "Ligne A",
    **overrides: object,
) -> ProductionLine:
    values: dict[str, object] = {"name": name, "is_active": True}
    values.update(overrides)
    production_line = ProductionLine(**values)
    session.add(production_line)
    return production_line


def make_ticket(
    session: Session,
    *,
    category: Category,
    requester: User,
    title: str = "Ticket de test",
    **overrides: object,
) -> Ticket:
    values: dict[str, object] = {
        "title": title,
        "description": "Description du ticket de test",
        "category": category,
        "requester": requester,
        "problem_date": date(2026, 1, 15),
    }
    values.update(overrides)
    ticket = Ticket(**values)
    session.add(ticket)
    return ticket


def make_attachment(
    session: Session,
    *,
    ticket: Ticket,
    uploader: User,
    file_name: str = "capture.png",
    stored_name: str = "capture-001.png",
    **overrides: object,
) -> Attachment:
    values: dict[str, object] = {
        "ticket": ticket,
        "uploader": uploader,
        "file_name": file_name,
        "stored_name": stored_name,
        "file_path": f"uploads/{stored_name}",
        "mime_type": "image/png",
        "file_size": 1024,
        "attachment_type": "SCREENSHOT",
    }
    values.update(overrides)
    attachment = Attachment(**values)
    session.add(attachment)
    return attachment
