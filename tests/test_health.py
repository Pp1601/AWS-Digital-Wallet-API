import io
import json
import logging

from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_request_id_echoed(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "abc-123"})

    assert response.headers["X-Request-ID"] == "abc-123"


def test_request_id_generated_and_logged_as_json(client: TestClient) -> None:
    stream = io.StringIO()
    handler = logging.getLogger().handlers[0]  # the JSON handler installed by create_app
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)

    response = client.get("/health")

    request_id = response.headers["X-Request-ID"]
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert any(line["request_id"] == request_id for line in lines)
