import re
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.orm import Session

from app.api.deps import get_ldap_authenticator, get_ticket_service
from app.core.config import SUPPORTED_IMAGE_MIME_TYPES, settings
from app.core.database import get_db
from app.main import app
from app.services.attachment_storage import AttachmentStorage
from app.services.ticket_service import TicketService

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _test_database_url() -> URL:
    base_url = make_url(settings.database_url)
    if not base_url.database:
        raise RuntimeError("DATABASE_URL must include a database name")
    if base_url.database.endswith("_test"):
        raise RuntimeError(
            "Refusing to run tests when DATABASE_URL already targets a test database"
        )

    test_database = f"{base_url.database}_test"
    if test_database == base_url.database:
        raise RuntimeError("Refusing to run tests against the development database")
    if not test_database.endswith("_test"):
        raise RuntimeError("Test database name must end with '_test'")
    if not re.fullmatch(r"[A-Za-z0-9_]+", test_database):
        raise RuntimeError("Test database name contains unsupported characters")

    return base_url.set(database=test_database)


def _admin_engine(test_url: URL) -> Engine:
    return create_engine(
        test_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )


def _drop_test_database(test_url: URL) -> None:
    database = test_url.database
    assert database is not None and database.endswith("_test")

    engine = _admin_engine(test_url)
    with engine.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) "
                "FROM pg_stat_activity "
                "WHERE datname = :database AND pid <> pg_backend_pid()"
            ),
            {"database": database},
        )
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))
    engine.dispose()


def _create_test_database(test_url: URL) -> None:
    database = test_url.database
    assert database is not None and database.endswith("_test")

    engine = _admin_engine(test_url)
    with engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{database}"'))
    engine.dispose()


@pytest.fixture(scope="session")
def test_database_url() -> Generator[str, None, None]:
    test_url = _test_database_url()

    _drop_test_database(test_url)
    _create_test_database(test_url)

    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_config.attributes["database_url"] = test_url.render_as_string(
        hide_password=False
    )

    try:
        command.upgrade(alembic_config, "head")
        yield test_url.render_as_string(hide_password=False)
    finally:
        _drop_test_database(test_url)


@pytest.fixture(scope="session")
def test_engine(test_database_url: str) -> Generator[Engine, None, None]:
    engine = create_engine(test_database_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    with test_engine.connect() as connection:
        connection.execute(text("ALTER SEQUENCE ticket_number_seq RESTART WITH 1"))
        connection.commit()

        transaction = connection.begin()
        session = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            yield session
        finally:
            session.close()
            if transaction.is_active:
                transaction.rollback()


@pytest.fixture
def attachment_storage(tmp_path: Path) -> AttachmentStorage:
    return AttachmentStorage(
        tmp_path / "uploads",
        max_size_bytes=10 * 1024 * 1024,
        allowed_mime_types=SUPPORTED_IMAGE_MIME_TYPES,
    )


@pytest.fixture
def api_client(
    db_session: Session,
    attachment_storage: AttachmentStorage,
) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    def override_get_ticket_service() -> TicketService:
        return TicketService(db_session, storage=attachment_storage)

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_ticket_service] = override_get_ticket_service
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_ticket_service, None)


@pytest.fixture
def override_ldap() -> Generator[Callable[[object], None], None, None]:
    def install(provider: object) -> None:
        app.dependency_overrides[get_ldap_authenticator] = lambda: provider

    try:
        yield install
    finally:
        app.dependency_overrides.pop(get_ldap_authenticator, None)
