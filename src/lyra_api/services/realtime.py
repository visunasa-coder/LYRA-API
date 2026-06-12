import datetime
import hashlib
import json
import threading

from google import genai

from lyra_api.schemas import RealtimeSessionRequest, RealtimeSessionResponse
from lyra_api.secret_store import SecretStore


class GeminiRealtimeService:
    def __init__(self, secret_store: SecretStore, default_model: str):
        self.secret_store = secret_store
        self.default_model = default_model
        self._client_lock = threading.Lock()
        self._client: genai.Client | None = None
        self._client_key_hash: str | None = None

    @property
    def configured(self) -> bool:
        return self.secret_store.configured()

    def set_api_key(self, api_key: str) -> None:
        clean_key = api_key.strip()
        if (
            len(clean_key) < 20
            or len(clean_key) > 300
            or any(character.isspace() for character in clean_key)
            or clean_key.lower().startswith("your_")
        ):
            raise ValueError("Enter a valid Gemini provider API key.")
        self.secret_store.set(clean_key)

    def _get_client(self, api_key: str) -> genai.Client:
        key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        with self._client_lock:
            if self._client is None or self._client_key_hash != key_hash:
                if self._client is not None:
                    self._client.close()
                self._client = genai.Client(
                    api_key=api_key,
                    http_options={"api_version": "v1alpha"},
                )
                self._client_key_hash = key_hash
            return self._client

    def create_session(
        self, request: RealtimeSessionRequest
    ) -> RealtimeSessionResponse:
        api_key = self.secret_store.get()
        if not api_key:
            raise RuntimeError("Gemini provider setup is required.")
        if len(json.dumps(request.tools, separators=(",", ":"))) > 100_000:
            raise ValueError("Realtime tool declarations are too large.")

        model = request.model or self.default_model
        live_config = {
            "response_modalities": ["AUDIO"],
            "input_audio_transcription": {},
            "output_audio_transcription": {},
            "system_instruction": request.system_instruction,
            "speech_config": {
                "voice_config": {
                    "prebuilt_voice_config": {"voice_name": request.voice},
                }
            },
            "realtime_input_config": {
                "automatic_activity_detection": {
                    "disabled": False,
                    "start_of_speech_sensitivity": "START_SENSITIVITY_HIGH",
                    "end_of_speech_sensitivity": "END_SENSITIVITY_HIGH",
                    "prefix_padding_ms": 40,
                    "silence_duration_ms": 450,
                }
            },
            "context_window_compression": {"sliding_window": {}},
            "session_resumption": {},
            "tools": [{"function_declarations": request.tools}],
        }

        now = datetime.datetime.now(tz=datetime.timezone.utc)
        client = self._get_client(api_key)
        token = client.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": now + datetime.timedelta(minutes=30),
                "new_session_expire_time": now + datetime.timedelta(minutes=1),
                "live_connect_constraints": {
                    "model": model,
                    "config": live_config,
                },
                "http_options": {"api_version": "v1alpha"},
            }
        )

        setup = {
            "model": f"models/{model}",
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": request.voice},
                    }
                },
            },
            "systemInstruction": {
                "parts": [{"text": request.system_instruction}]
            },
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
            "realtimeInputConfig": {
                "automaticActivityDetection": {
                    "disabled": False,
                    "startOfSpeechSensitivity": "START_SENSITIVITY_HIGH",
                    "endOfSpeechSensitivity": "END_SENSITIVITY_HIGH",
                    "prefixPaddingMs": 40,
                    "silenceDurationMs": 450,
                }
            },
            "contextWindowCompression": {"slidingWindow": {}},
            "sessionResumption": {},
            "tools": [{"functionDeclarations": request.tools}],
        }
        return RealtimeSessionResponse(
            token=token.name,
            model=model,
            setup=setup,
        )

    async def close(self) -> None:
        with self._client_lock:
            client = self._client
            self._client = None
            self._client_key_hash = None
        if client is not None:
            client.close()
