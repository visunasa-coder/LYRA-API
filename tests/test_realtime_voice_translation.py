import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import auth, issue_key
from lyra_api.config import Settings
from lyra_api.providers.base import ProviderResponse
from lyra_api.providers.stt import (
    SpeechModelNotConfigured,
    SpeechToTextResult,
    FasterWhisperSTTProvider,
)


def test_meeting_audio_requires_audio_file(client: TestClient) -> None:
    headers = auth(issue_key(client))
    response = client.post(
        "/translate/meeting/audio",
        headers=headers,
        data={
            "meeting_id": "missing-audio",
            "speaker": "Vishal",
            "source_lang": "auto",
            "target_langs": "English,Hindi",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Audio file is required."


def test_faster_whisper_missing_model_returns_safe_error(tmp_path: Path) -> None:
    def missing_model(*args, **kwargs):
        raise RuntimeError("model files are unavailable")

    provider = FasterWhisperSTTProvider(
        Settings(environment="test"),
        model_factory=missing_model,
    )
    audio_path = tmp_path / "chunk.webm"
    audio_path.write_bytes(b"fake audio")

    with pytest.raises(SpeechModelNotConfigured) as error:
        asyncio.run(provider.transcribe(audio_path, source_lang="auto"))

    assert str(error.value) == "Speech model is not configured"


def test_meeting_audio_translates_mocked_stt_to_multiple_languages(
    client: TestClient,
) -> None:
    headers = auth(issue_key(client))

    class FakeSTT:
        async def transcribe(self, audio_path, *, source_lang="auto"):
            assert Path(audio_path).is_file()
            return SpeechToTextResult(
                text="Hello team",
                language="en",
                language_probability=0.99,
                duration_seconds=1.2,
                model="fake-whisper",
            )

        async def close(self):
            return None

    async def complete(request, *, preferred=None, provider_order=None):
        prompt = request.messages[-1].content
        target = "Hindi" if "Hindi" in prompt else "English"
        return ProviderResponse(
            content=f"{target} translation",
            model="fake-translator",
            provider="test-provider",
        )

    client.app.state.stt = FakeSTT()
    client.app.state.providers.complete = complete

    response = client.post(
        "/translate/meeting/audio",
        headers=headers,
        data={
            "meeting_id": "audio-demo",
            "speaker": "Vishal",
            "source_lang": "auto",
            "target_langs": '["English","Hindi"]',
        },
        files={"audio": ("chunk.webm", b"not a real audio file", "audio/webm")},
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["meeting_id"] == "audio-demo"
    assert payload["speaker"] == "Vishal"
    assert payload["source_lang"] == "English"
    assert payload["detected_text"] == "Hello team"
    assert payload["translations"] == {
        "English": "English translation",
        "Hindi": "Hindi translation",
    }
    assert payload["created_at"]

    transcript = client.get(
        "/translate/meeting/audio-demo/transcript",
        headers=headers,
    )
    assert transcript.status_code == 200
    assert transcript.json()["count"] == 2
