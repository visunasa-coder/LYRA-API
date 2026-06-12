from fastapi.testclient import TestClient

from conftest import auth, issue_key


def test_memory_upsert_search_and_delete_by_source(client: TestClient) -> None:
    api_key = issue_key(client)
    headers = auth(api_key)
    payload = {
        "content": "Prefers concise technical responses",
        "tags": ["Preference", "Work"],
        "source": "lyra-desktop",
        "external_id": "19",
    }
    created = client.post("/v1/memories", headers=headers, json=payload)
    updated = client.post(
        "/v1/memories",
        headers=headers,
        json={**payload, "content": "Prefers concise technical answers"},
    )
    found = client.get(
        "/v1/memories",
        headers=headers,
        params={"query": "concise"},
    )

    assert created.status_code == 201, created.text
    assert updated.status_code == 201, updated.text
    assert updated.json()["id"] == created.json()["id"]
    assert len(found.json()) == 1
    assert found.json()[0]["tags"] == ["preference", "work"]

    deleted = client.delete(
        "/v1/memories/by-source/lyra-desktop/19",
        headers=headers,
    )
    assert deleted.json() == {"deleted": True}


def test_realtime_status_requires_configuration(client: TestClient) -> None:
    api_key = issue_key(client)
    headers = auth(api_key)

    status = client.get("/v1/realtime/status", headers=headers)
    session = client.post(
        "/v1/realtime/sessions",
        headers=headers,
        json={
            "system_instruction": "You are a test assistant.",
            "tools": [],
        },
    )

    assert status.status_code == 200
    assert status.json()["configured"] is False
    assert session.status_code == 428
