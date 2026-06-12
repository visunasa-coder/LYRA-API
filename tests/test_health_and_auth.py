from fastapi.testclient import TestClient

from conftest import auth, issue_key


def test_health_endpoints(client: TestClient) -> None:
    assert client.get("/health/live").json()["status"] == "ok"
    assert client.get("/health/ready").json()["status"] == "ready"


def test_protected_endpoint_requires_key(client: TestClient) -> None:
    response = client.get("/v1/models")
    assert response.status_code == 401


def test_key_scope_is_enforced(client: TestClient) -> None:
    api_key = issue_key(client, scopes=["knowledge:read"])
    response = client.post(
        "/v1/chat/completions",
        headers=auth(api_key),
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )
    assert response.status_code == 403

