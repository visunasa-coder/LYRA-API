from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lyra_api.config import Settings
from lyra_api.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        environment="test",
        database_path=tmp_path / "lyra-test.db",
        gemini_secret_path=tmp_path / "gemini-key.dpapi",
        bootstrap_admin_token="test-bootstrap-token",
        key_hash_secret="test-key-hash-secret",
        rate_limit_per_minute=1_000,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def issue_key(
    client: TestClient,
    *,
    tenant_name: str = "Test Tenant",
    key_name: str = "test-key",
    scopes: list[str] | None = None,
) -> str:
    response = client.post(
        "/v1/admin/api-keys",
        headers={"X-LYRA-Bootstrap-Token": "test-bootstrap-token"},
        json={
            "tenant_name": tenant_name,
            "key_name": key_name,
            "scopes": scopes
            or [
                "chat:write",
                "knowledge:read",
                "knowledge:write",
                "memory:read",
                "memory:write",
                "provider:write",
                "realtime:write",
                "audio:read",
                "audio:write",
                "automation:write",
                "automation:approve",
                "message:read",
                "message:write",
                "audit:read",
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["api_key"]


def auth(api_key: str) -> dict[str, str]:
    return {"X-LYRA-API-Key": api_key}
