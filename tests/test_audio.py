from pathlib import Path

from fastapi.testclient import TestClient

from conftest import auth, issue_key
from lyra_api.config import Settings
from lyra_api.main import create_app


class FakeVoiceService:
    async def status(self):
        return {
            "status": "ready",
            "speech_to_text": "loaded",
            "text_to_speech": "loaded",
        }

    async def voices(self):
        return {
            "default_voice": "af_sarah",
            "voices": [
                {
                    "id": "af_sarah",
                    "name": "Sarah",
                    "language": "en-US",
                    "gender": "female",
                    "source": "kokoro",
                }
            ],
        }

    async def synthesize(self, *, text, voice, speed):
        return b"RIFFfakeWAVE" + text.encode()

    async def transcribe(self, *, audio, language):
        return {
            "text": "Hello LYRA",
            "language": language or "en",
            "language_probability": 0.99,
            "duration_seconds": 1.0,
            "model": "small.en",
        }

    async def close(self):
        return None


def make_voice_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        environment="test",
        database_path=tmp_path / "lyra-test.db",
        gemini_secret_path=tmp_path / "gemini-key.dpapi",
        bootstrap_admin_token="test-bootstrap-token",
        key_hash_secret="test-key-hash-secret",
        rate_limit_per_minute=1_000,
    )
    return TestClient(
        create_app(settings, voice_service=FakeVoiceService())
    )


def test_audio_status_voices_speech_and_transcription(tmp_path: Path) -> None:
    with make_voice_client(tmp_path) as client:
        api_key = issue_key(client)
        headers = auth(api_key)

        status = client.get("/v1/audio/status", headers=headers)
        voices = client.get("/v1/voices", headers=headers)
        speech = client.post(
            "/v1/audio/speech",
            headers=headers,
            json={"input": "Hello", "voice": "af_sarah"},
        )
        transcription = client.post(
            "/v1/audio/transcriptions?language=en",
            headers={**headers, "Content-Type": "audio/wav"},
            content=b"RIFF0000WAVEdata",
        )

    assert status.status_code == 200
    assert status.json()["available"] is True
    assert voices.json()["default_voice"] == "af_sarah"
    assert speech.status_code == 200
    assert speech.content.startswith(b"RIFF")
    assert transcription.status_code == 200
    assert transcription.json()["text"] == "Hello LYRA"


def test_audio_scopes_are_required(tmp_path: Path) -> None:
    with make_voice_client(tmp_path) as client:
        api_key = issue_key(client, scopes=["chat:write"])
        response = client.get("/v1/audio/status", headers=auth(api_key))

    assert response.status_code == 403

