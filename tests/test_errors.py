from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient


def test_unknown_route_404(client: TestClient) -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not Found"}}


def test_wrong_method_405(client: TestClient) -> None:
    response = client.get("/transfers")

    assert response.status_code == 405
    assert response.json() == {
        "error": {"code": "method_not_allowed", "message": "Method Not Allowed"}
    }
    assert response.headers["Allow"] == "POST"


def test_http_exception_raised_by_the_app(client: TestClient) -> None:
    def teapot() -> None:
        raise HTTPException(418, "short and stout", headers={"X-Teapot": "yes"})

    assert isinstance(client.app, FastAPI)
    client.app.get("/teapot")(teapot)

    response = client.get("/teapot")

    assert response.status_code == 418
    assert response.json() == {"error": {"code": "http_error", "message": "short and stout"}}
    assert response.headers["X-Teapot"] == "yes"


def test_openapi_documents_the_real_error_bodies(client: TestClient) -> None:
    expected = {
        ("post", "/auth/register"): {"409", "422"},
        ("post", "/auth/login"): {"401", "422"},
        ("post", "/accounts"): {"401"},
        ("get", "/accounts/{account_id}"): {"401", "404", "422"},
        ("get", "/accounts/{account_id}/statement"): {"401", "404", "422"},
        ("post", "/accounts/{account_id}/deposits"): {"400", "401", "404", "409", "422"},
        ("post", "/transfers"): {"400", "401", "404", "409", "422"},
        ("get", "/admin/accounts"): {"401", "403", "422"},
        ("get", "/admin/transactions"): {"401", "403", "422"},
    }
    paths = client.get("/openapi.json").json()["paths"]

    for (method, path), statuses in expected.items():
        responses = paths[path][method]["responses"]
        assert {status for status in responses if status >= "400"} == statuses, path
        for status in statuses:
            schema = responses[status]["content"]["application/json"]["schema"]
            assert schema == {"$ref": "#/components/schemas/ErrorOut"}, (path, status)
