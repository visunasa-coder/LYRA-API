from fastapi.testclient import TestClient

from conftest import auth, issue_key


def test_knowledge_is_retrieved_for_chat(client: TestClient) -> None:
    api_key = issue_key(client)
    headers = auth(api_key)
    document = client.post(
        "/v1/knowledge/documents",
        headers=headers,
        json={
            "domain": "school",
            "title": "Attendance policy",
            "content": (
                "Students must maintain at least 75 percent attendance. "
                "Medical exceptions require documented approval."
            ),
        },
    )
    assert document.status_code == 201, document.text

    search = client.post(
        "/v1/knowledge/search",
        headers=headers,
        json={
            "domain": "school",
            "query": "What attendance percentage is required?",
        },
    )
    assert search.status_code == 200
    assert search.json()["results"][0]["title"] == "Attendance policy"

    chat = client.post(
        "/v1/chat/completions",
        headers=headers,
        json={
            "domain": "school",
            "messages": [
                {
                    "role": "user",
                    "content": "What attendance percentage is required?",
                }
            ],
        },
    )
    assert chat.status_code == 200
    assert chat.json()["citations"][0]["reference"] == "K1"


def test_knowledge_is_isolated_by_tenant(client: TestClient) -> None:
    first_key = issue_key(client, tenant_name="Tenant One", key_name="one")
    second_key = issue_key(client, tenant_name="Tenant Two", key_name="two")
    client.post(
        "/v1/knowledge/documents",
        headers=auth(first_key),
        json={
            "domain": "general",
            "title": "Private handbook",
            "content": "The private launch phrase is ALPHA-SEVEN.",
        },
    )

    response = client.post(
        "/v1/knowledge/search",
        headers=auth(second_key),
        json={
            "domain": "general",
            "query": "What is the private launch phrase?",
        },
    )
    assert response.status_code == 200
    assert response.json()["results"] == []

