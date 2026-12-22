import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session


class _DevSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str


def _use_test_database() -> None:
    """Point DATABASE_URL at <name>_test, creating it if needed. Must run before app is imported."""
    url = make_url(_DevSettings().database_url)
    name = f"{url.database}_test"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        query = text("SELECT 1 FROM pg_database WHERE datname = :name")
        if not connection.scalar(query, {"name": name}):
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    os.environ["DATABASE_URL"] = url.set(database=name).render_as_string(hide_password=False)


_use_test_database()
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret-never-use-outside-the-test-suite")

from app.auth import service as auth_service  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import User  # noqa: E402

PASSWORD = "s3nha-segura"

# the fixtures below TRUNCATE: never let them reach the dev database
assert engine.url.database.endswith("_test")


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> None:
    command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    yield
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE accounts, transactions, ledger_entries, idempotency_records, users "
                "RESTART IDENTITY CASCADE"
            )
        )


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def db_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


@pytest.fixture
def make_user(db_session: Session) -> Callable[[str], User]:
    def make(email: str) -> User:
        user = auth_service.register(db_session, email, PASSWORD)
        db_session.commit()
        return user

    return make


@pytest.fixture
def user(make_user: Callable[[str], User]) -> User:
    return make_user("ana@example.com")


@pytest.fixture
def auth_headers(db_session: Session) -> Callable[[User], dict[str, str]]:
    def headers(user: User) -> dict[str, str]:
        token = auth_service.authenticate(db_session, user.email, PASSWORD)
        return {"Authorization": f"Bearer {token}"}

    return headers


@pytest.fixture
def authenticated(
    client: TestClient, user: User, auth_headers: Callable[[User], dict[str, str]]
) -> None:
    """Make every request of `client` come from `user`."""
    client.headers.update(auth_headers(user))
