import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from conftest import auth, issue_key
from lyra_api.providers.base import ProviderResponse


TAMIL_DEMO_LINES = [
    ("வணக்கம்", "Hello."),
    ("உன் பேர் என்ன", "What is your name?"),
    ("நல்லா இருக்கியா", "Are you doing well?"),
    ("நான் விஷால் பேசுகிறேன்", "I am Vishal speaking."),
    ("நாளைக்கு மீட்டிங் இருக்கா", "Is there a meeting tomorrow?"),
]


def test_provider_success_uses_strict_translation_chain(
    client: TestClient,
) -> None:
    provider_orders: list[list[str] | None] = []
    headers = auth(issue_key(client))

    async def complete(request, *, preferred=None, provider_order=None):
        provider_orders.append(provider_order)
        return ProviderResponse(
            content="Hello.",
            model="demo-model",
            provider="openai",
        )

    client.app.state.providers.complete = complete
    response = client.post(
        "/translate/meeting",
        headers=headers,
        json={
            "text": "வணக்கம்",
            "source_lang": "Tamil",
            "target_lang": "English",
            "speaker": "Vishal",
            "meeting_id": "provider-demo",
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert provider_orders == [["gemini", "openai", "ollama"]]
    assert payload["provider"] == "openai"
    assert payload["error"] is None
    assert payload["speaker"] == "Vishal"
    assert payload["meeting_id"] == "provider-demo"
    assert payload["timestamp"]


def test_tamil_fallback_transcript_exports_and_delete(
    client: TestClient,
) -> None:
    headers = auth(issue_key(client))

    async def exhausted(request, *, preferred=None, provider_order=None):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    client.app.state.providers.complete = exhausted
    meeting_id = "tamil-demo"
    for tamil, english in TAMIL_DEMO_LINES:
        response = client.post(
            "/translate/meeting",
            headers=headers,
            json={
                "text": tamil,
                "source_lang": "Tamil",
                "target_lang": "English",
                "speaker": "Vishal",
                "meeting_id": meeting_id,
            },
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["original"] == tamil
        assert payload["translated"] == english
        assert payload["provider"] == "deterministic-fallback"
        assert "RESOURCE_EXHAUSTED" in payload["error"]

    transcript = client.get(
        f"/translate/meeting/{meeting_id}/transcript",
        headers=headers,
    ).json()
    assert transcript["count"] == len(TAMIL_DEMO_LINES)
    assert transcript["events"][0]["speaker"] == "Vishal"
    assert transcript["events"][-1]["original"] == TAMIL_DEMO_LINES[-1][0]

    text_export = client.get(
        f"/translate/meeting/{meeting_id}/export.txt",
        headers=headers,
    )
    assert text_export.status_code == 200
    assert "LYRA Meeting Transcript" in text_export.text
    assert TAMIL_DEMO_LINES[-1][0] in text_export.text
    assert "attachment;" in text_export.headers["content-disposition"]

    json_export = client.get(
        f"/translate/meeting/{meeting_id}/export.json",
        headers=headers,
    )
    assert json_export.status_code == 200
    assert json_export.json()["count"] == len(TAMIL_DEMO_LINES)
    assert "attachment;" in json_export.headers["content-disposition"]

    deleted = client.delete(
        f"/translate/meeting/{meeting_id}/transcript",
        headers=headers,
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == len(TAMIL_DEMO_LINES)
    assert client.get(
        f"/translate/meeting/{meeting_id}/transcript",
        headers=headers,
    ).json()["events"] == []


def test_websocket_final_caption_is_persisted(client: TestClient) -> None:
    headers = auth(issue_key(client))

    async def exhausted(request, *, preferred=None, provider_order=None):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    client.app.state.providers.complete = exhausted
    meeting_id = "websocket-demo"

    with client.websocket_connect(
        f"/ws/meeting/{meeting_id}",
        headers=headers,
    ) as websocket:
        websocket.send_json(
            {
                "speaker": "Vishal",
                "source_lang": "ta-IN",
                "target_langs": ["English", "Hindi"],
                "text": "வணக்கம்",
                "is_final": True,
            }
        )
        caption = websocket.receive_json()

    assert caption["translations"]["English"] == "Hello."
    assert caption["translation_events"]["Hindi"]["provider"] == (
        "deterministic-fallback"
    )
    transcript = client.get(
        f"/translate/meeting/{meeting_id}/transcript",
        headers=headers,
    ).json()
    assert transcript["count"] == 2


def test_translation_http_routes_require_chat_scope(client: TestClient) -> None:
    payload = {
        "text": "Hello",
        "source_lang": "English",
        "target_lang": "Tamil",
    }
    assert client.post("/translate/text", json=payload).status_code == 401

    key = issue_key(client, scopes=["knowledge:read"])
    response = client.post(
        "/translate/text",
        headers=auth(key),
        json=payload,
    )
    assert response.status_code == 403


def test_meeting_websocket_requires_chat_scope(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as missing:
        with client.websocket_connect("/ws/meeting/auth-required"):
            pass
    assert missing.value.code == 4401

    key = issue_key(client, scopes=["knowledge:read"])
    with pytest.raises(WebSocketDisconnect) as forbidden:
        with client.websocket_connect(
            "/ws/meeting/scope-required",
            headers=auth(key),
        ):
            pass
    assert forbidden.value.code == 4403
