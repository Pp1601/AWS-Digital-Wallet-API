import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.deps import get_current_user
from app.config import settings
from app.main import create_app
from app.models import User

CREDENTIALS = {"email": "ana@example.com", "password": "s3nha-segura"}


def _me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, str]:
    return {"id": str(user.id)}


@pytest.fixture
def me_client() -> Iterator[TestClient]:
    # exercises the dependency on its own, through a test-only route
    app = create_app()
    app.get("/_me")(_me)
    with TestClient(app) as test_client:
        yield test_client


def _register_and_login(client: TestClient) -> tuple[str, str]:
    user_id = client.post("/auth/register", json=CREDENTIALS).json()["id"]
    token = client.post("/auth/login", json=CREDENTIALS).json()["access_token"]
    return user_id, token


def _assert_invalid_token(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/_me", headers=headers)

    assert response.status_code == 401
    assert response.json() == {"error": {"code": "invalid_token", "message": "Invalid token"}}
    assert response.headers["WWW-Authenticate"] == "Bearer"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _sign(claims: dict[str, Any], secret: str | None = None) -> str:
    now = datetime.now(UTC)
    defaults = {"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(minutes=30)}
    return jwt.encode(
        defaults | claims, secret or settings.jwt_secret.get_secret_value(), algorithm="HS256"
    )


def test_register_and_login(me_client: TestClient) -> None:
    registered = me_client.post(
        "/auth/register", json=CREDENTIALS | {"email": "  Ana@Example.com "}
    )

    assert registered.status_code == 201
    user_id = registered.json()["id"]
    assert registered.json() == {"id": user_id, "email": "ana@example.com", "role": "user"}

    login = me_client.post("/auth/login", json=CREDENTIALS | {"email": "ANA@example.com"})

    assert login.status_code == 200
    token = login.json()["access_token"]
    assert login.json() == {"access_token": token, "token_type": "bearer", "expires_in": 1800}
    claims = jwt.decode(token, settings.jwt_secret.get_secret_value(), algorithms=["HS256"])
    assert (claims["sub"], claims["role"]) == (user_id, "user")
    assert claims["exp"] - claims["iat"] == 1800
    assert me_client.get("/_me", headers=_bearer(token)).json() == {"id": user_id}


def test_duplicate_email_409(client: TestClient) -> None:
    client.post("/auth/register", json=CREDENTIALS)

    response = client.post("/auth/register", json=CREDENTIALS | {"email": "ANA@EXAMPLE.COM"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize(
    "body",
    [
        CREDENTIALS | {"email": "not-an-email"},
        CREDENTIALS | {"password": "x" * 7},
        CREDENTIALS | {"password": "x" * 129},
    ],
)
def test_register_invalid_input_422(client: TestClient, body: dict[str, str]) -> None:
    assert client.post("/auth/register", json=body).status_code == 422


@pytest.mark.parametrize("password", ["x" * 8, "x" * 128])
def test_password_length_limits_accepted(client: TestClient, password: str) -> None:
    body = CREDENTIALS | {"password": password}

    assert client.post("/auth/register", json=body).status_code == 201


def test_wrong_password_401_same_message_as_unknown_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/auth/register", json=CREDENTIALS)
    verified: list[str] = []
    verify = service.hasher.verify

    def spy(password: str, password_hash: str) -> bool:
        verified.append(password_hash)
        return verify(password, password_hash)

    monkeypatch.setattr(service.hasher, "verify", spy)

    wrong = client.post("/auth/login", json=CREDENTIALS | {"password": "wrong"})
    unknown = client.post("/auth/login", json=CREDENTIALS | {"email": "bob@example.com"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    assert len(verified) == 2  # an unknown email costs a hash verification too


def test_password_stored_hashed(client: TestClient, db_session: Session) -> None:
    client.post("/auth/register", json=CREDENTIALS)

    password_hash = db_session.scalars(select(User.password_hash)).one()

    assert password_hash.startswith("$argon2")
    assert CREDENTIALS["password"] not in password_hash


def test_expired_token_401(me_client: TestClient) -> None:
    user_id, _ = _register_and_login(me_client)
    expired = _sign({"sub": user_id, "exp": datetime.now(UTC) - timedelta(seconds=1)})

    _assert_invalid_token(me_client, _bearer(expired))


def test_tampered_token_401(me_client: TestClient) -> None:
    user_id, _ = _register_and_login(me_client)
    forged = _sign({"sub": user_id}, secret="another-secret-" * 4)

    _assert_invalid_token(me_client, _bearer(forged))


def test_token_of_deleted_user_401(me_client: TestClient, db_session: Session) -> None:
    _, token = _register_and_login(me_client)
    db_session.execute(delete(User))
    db_session.commit()

    _assert_invalid_token(me_client, _bearer(token))


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic YW5hOng="},
        {"Authorization": "Bearer"},
        _bearer("garbage"),
        _bearer(_sign({"sub": "not-a-uuid"})),
    ],
)
def test_missing_or_malformed_token_401(me_client: TestClient, headers: dict[str, str]) -> None:
    _assert_invalid_token(me_client, headers)
