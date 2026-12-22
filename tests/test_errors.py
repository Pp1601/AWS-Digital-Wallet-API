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
