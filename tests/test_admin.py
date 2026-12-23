import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import service as auth_service
from app.cli import main
from app.main import create_app
from app.models import Account, Transaction, User
from tests.conftest import PASSWORD

Headers = dict[str, str]


@pytest.fixture
def admin(
    db_session: Session,
    make_user: Callable[[str], User],
    auth_headers: Callable[[User], Headers],
) -> Headers:
    user = make_user("admin@example.com")
    user.role = "admin"
    db_session.commit()
    return auth_headers(user)


@pytest.fixture
def ledger(db_session: Session, make_user: Callable[[str], User]) -> tuple[list[str], list[int]]:
    """Two owners, two accounts, four transactions on consecutive days."""
    accounts = [
        Account(owner_id=make_user(email).id, balance_cents=0)
        for email in ("ana@example.com", "bob@example.com")
    ]
    db_session.add_all(accounts)
    db_session.flush()
    a, b = (account.id for account in accounts)
    transactions = []
    for day, (kind, source, target) in enumerate(
        [("deposit", None, a), ("transfer", a, b), ("deposit", None, b), ("transfer", b, a)], 1
    ):
        transaction = Transaction(
            type=kind,
            amount_cents=day * 100,
            from_account_id=source,
            to_account_id=target,
            created_at=datetime(2026, 1, day, tzinfo=UTC),
        )
        db_session.add(transaction)
        db_session.flush()
        transactions.append(transaction.id)
    db_session.commit()
    return [str(a), str(b)], transactions


def _ids(client: TestClient, admin: Headers, **params: Any) -> list[int]:
    response = client.get("/admin/transactions", params=params, headers=admin)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_admin_sees_all_transactions(
    client: TestClient, admin: Headers, ledger: tuple[list[str], list[int]]
) -> None:
    (a, b), tx = ledger
    response = client.get("/admin/transactions", headers=admin)

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == tx[::-1]
    assert body["next_before_id"] is None
    newest = body["items"][0]
    assert datetime.fromisoformat(newest.pop("created_at")) == datetime(2026, 1, 4, tzinfo=UTC)
    assert newest == {
        "id": tx[3],
        "type": "transfer",
        "amount_cents": 400,
        "from_account_id": b,
        "to_account_id": a,
    }


def test_admin_transactions_pagination(
    client: TestClient, admin: Headers, ledger: tuple[list[str], list[int]]
) -> None:
    _, tx = ledger
    first = client.get("/admin/transactions?limit=3", headers=admin).json()

    assert first["next_before_id"] == tx[1]
    assert _ids(client, admin, limit=3, before_id=tx[1]) == [tx[0]]


def test_admin_filters(
    client: TestClient, admin: Headers, ledger: tuple[list[str], list[int]]
) -> None:
    (a, b), tx = ledger

    assert _ids(client, admin, type="deposit") == [tx[2], tx[0]]
    assert _ids(client, admin, account_id=a) == [tx[3], tx[1], tx[0]]  # source or destination
    # from is inclusive, to is exclusive; naive values are UTC
    assert _ids(client, admin, **{"from": "2026-01-02T00:00:00", "to": "2026-01-04"}) == [
        tx[2],
        tx[1],
    ]
    assert _ids(client, admin, **{"from": "2026-01-01T21:00:00-03:00"}) == tx[:0:-1]
    combined = {"type": "transfer", "account_id": b, "from": "2026-01-03", "to": "2026-01-05"}
    assert _ids(client, admin, **combined) == [tx[3]]


@pytest.mark.parametrize(
    "path",
    [
        "/admin/transactions?from=2026-01-02&to=2026-01-02",
        "/admin/transactions?from=2026-01-03&to=2026-01-02T00:00:00Z",
        "/admin/transactions?from=ontem",
        "/admin/transactions?type=withdrawal",
        "/admin/transactions?limit=101",
        f"/admin/transactions?before_id={2**63}",
        "/admin/accounts?limit=0",
        "/admin/accounts?before_id=1",
    ],
)
def test_admin_rejects_invalid_params(client: TestClient, admin: Headers, path: str) -> None:
    response = client.get(path, headers=admin)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_admin_lists_all_accounts(
    client: TestClient, admin: Headers, ledger: tuple[list[str], list[int]]
) -> None:
    accounts = sorted(ledger[0], key=uuid.UUID, reverse=True)

    first = client.get("/admin/accounts?limit=1", headers=admin).json()
    assert [item["id"] for item in first["items"]] == accounts[:1]
    assert first["next_before_id"] == accounts[0]
    assert set(first["items"][0]) == {"id", "owner_id", "balance_cents", "created_at"}

    rest = client.get(f"/admin/accounts?before_id={accounts[0]}", headers=admin).json()
    assert [item["id"] for item in rest["items"]] == accounts[1:]
    assert rest["next_before_id"] is None


@pytest.mark.parametrize("path", ["/admin/accounts", "/admin/transactions"])
def test_user_gets_403_on_admin_routes(
    client: TestClient, user: User, auth_headers: Callable[[User], Headers], path: str
) -> None:
    response = client.get(path, headers=auth_headers(user))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert client.get(path).status_code == 401


def test_role_is_read_from_the_database_not_the_token(
    client: TestClient, admin: Headers, db_session: Session
) -> None:
    db_session.scalars(select(User)).one().role = "user"  # the token still claims admin
    db_session.commit()

    assert client.get("/admin/accounts", headers=admin).status_code == 403


def test_admin_has_no_write_routes() -> None:
    # app.routes nests included routers, so it has to be walked through iter_route_contexts
    admin_routes = [
        route
        for route in iter_route_contexts(create_app().routes)
        if (route.path or "").startswith("/admin")
    ]

    assert {route.path for route in admin_routes} == {"/admin/accounts", "/admin/transactions"}
    for route in admin_routes:
        assert not {"POST", "PUT", "PATCH", "DELETE"} & set(route.methods or ())


def test_register_cannot_set_role(client: TestClient, db_session: Session) -> None:
    body = {"email": "eve@example.com", "password": PASSWORD, "role": "admin"}

    assert client.post("/auth/register", json=body).status_code == 201
    assert db_session.scalars(select(User)).one().role == "user"


def test_cli_create_admin(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)

    assert main(["create-admin", "--email", "Root@Example.com"]) == 0

    out, err = capsys.readouterr()
    assert out == "created admin root@example.com\n"
    assert PASSWORD not in out + err
    assert db_session.scalars(select(User)).one().role == "admin"
    assert auth_service.authenticate(db_session, "root@example.com", PASSWORD)


def test_cli_promotes_existing_user(
    db_session: Session,
    user: User,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)

    assert main(["create-admin", "--email", " ANA@example.com "]) == 0

    assert capsys.readouterr().out == "promoted ana@example.com\n"
    db_session.refresh(user)
    assert user.role == "admin"
    assert auth_service.authenticate(db_session, user.email, PASSWORD)  # password untouched


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("root@example.com", None),
        ("root@example.com", ""),
        ("root@example.com", "curta12"),
        ("root@example.com", "x" * 129),
        ("not-an-email", PASSWORD),
    ],
)
def test_cli_rejects_invalid_input(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    email: str,
    password: str | None,
) -> None:
    if password is None:
        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("ADMIN_PASSWORD", password)

    assert main(["create-admin", "--email", email]) == 2

    out, err = capsys.readouterr()
    assert out == "" and err
    assert not password or password not in err
    assert db_session.scalars(select(User)).all() == []
