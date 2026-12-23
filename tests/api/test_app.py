from fastapi.testclient import TestClient

from substantiate.api.app import create_app


def test_health_returns_ok() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_route_is_404() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/v1/does-not-exist")

    assert response.status_code == 404


def test_openapi_document_lists_health() -> None:
    with TestClient(create_app()) as client:
        document = client.get("/openapi.json").json()

    assert "/v1/health" in document["paths"]
