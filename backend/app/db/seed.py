"""Idempotent reference-data seeding."""

from collections.abc import Sequence

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import Category

INITIAL_CATEGORIES: Sequence[str] = (
    "Déclaration erronée",
    "Non-déclaration",
    "Nouvelle validation de moule",
)


def seed_categories(session: Session) -> int:
    """Insert missing initial categories and return the number inserted."""
    statement = (
        insert(Category)
        .values([{"name": name} for name in INITIAL_CATEGORIES])
        .on_conflict_do_nothing(index_elements=["name"])
        .returning(Category.name)
    )
    result = session.execute(statement)
    return len(result.all())


def main() -> None:
    with SessionLocal() as session:
        inserted = seed_categories(session)
        session.commit()

    print(f"Catégories initiales : {inserted} ajoutée(s).")


if __name__ == "__main__":
    main()
