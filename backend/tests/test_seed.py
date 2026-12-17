from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.seed import INITIAL_CATEGORIES, seed_categories
from app.models import Category


def test_seed_categories_is_idempotent(db_session: Session) -> None:
    assert seed_categories(db_session) == 3
    assert seed_categories(db_session) == 0

    categories = db_session.execute(
        select(Category).order_by(Category.name)
    ).scalars().all()

    assert {category.name for category in categories} == set(INITIAL_CATEGORIES)
    assert all(category.is_active for category in categories)
